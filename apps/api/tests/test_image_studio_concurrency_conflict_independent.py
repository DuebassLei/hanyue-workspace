"""Race distinct payloads using one key, with a forced simultaneous initial miss."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, local

from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.test_image_studio_concurrency_independent import setup_batch


def test_conflicting_concurrent_requests_create_one_batch(client, monkeypatch):
    from app import models
    from app.core.db import SessionLocal
    url, headers, body, dispatched = setup_batch(client, monkeypatch, 'independent-conflict')
    barrier, state = Barrier(2), local()
    scalar = Session.scalar

    def synchronized_scalar(self, statement, *args, **kwargs):
        result = scalar(self, statement, *args, **kwargs)
        if 'image_studio_batches.idempotency_key' in str(statement) and not getattr(state, 'seen', False):
            state.seen = True
            assert result is None
            barrier.wait(timeout=10)
        return result

    monkeypatch.setattr(Session, 'scalar', synchronized_scalar)
    bodies = [body, {**body, 'pageIds': body['pageIds'][:1]}]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = [future.result(timeout=30) for future in [
            pool.submit(client.post, url + '/batches', headers=headers, json=payload) for payload in bodies
        ]]
    assert sorted(r.status_code for r in responses) == [202, 409], [r.text for r in responses]
    winner = next(r.json() for r in responses if r.status_code == 202)
    assert next(r.json() for r in responses if r.status_code == 409)['code'] == 'idempotency_conflict'
    with SessionLocal() as db:
        batches = db.scalars(select(models.ImageStudioBatch).where(models.ImageStudioBatch.idempotency_key == body['idempotencyKey'])).all()
        jobs = db.scalars(select(models.BackgroundJob).where(models.BackgroundJob.payload['studioSnapshot']['projectId'].as_string() == url.rsplit('/', 1)[-1])).all()
        assert len(batches) == 1
        assert {j.id for j in jobs} == {item['jobId'] for item in winner['jobs']} == set(dispatched)
        assert len(dispatched) == len(jobs)
