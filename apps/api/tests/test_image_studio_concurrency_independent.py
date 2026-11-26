"""Independent SQLite concurrency and transaction checks; no real dispatch/provider."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, local

from sqlalchemy import select
from sqlalchemy.orm import Session


def setup_batch(client, monkeypatch, subject):
    from app.core import queue
    from app.services import image_provider
    dispatched = []
    monkeypatch.setattr(queue, 'dispatch', lambda job_id, **kw: dispatched.append(job_id))
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda *args: {
        'modelId': 'model-a', 'supportedImageSizes': {'3:4': '768x1024'},
    })
    token = client.post('/api/v1/auth/login', json={'subject': subject, 'displayName': subject}).json()['token']
    headers = {'Authorization': f'Bearer {token}'}
    project = client.post('/api/v1/ai/image-studio/projects', headers=headers, json={'title': 'batch'}).json()
    url = '/api/v1/ai/image-studio/projects/' + project['id']
    saved = client.put(url, headers=headers, json={'title': 'batch', 'revision': project['revision'],
                       'pages': [{'subject': 'cat'}, {'subject': 'dog'}]}).json()
    body = {'revision': saved['revision'], 'idempotencyKey': subject,
            'pageIds': [p['id'] for p in saved['pages']]}
    return url, headers, body, dispatched


def test_concurrent_same_key_after_both_miss(client, monkeypatch):
    from app import models
    from app.core.db import SessionLocal
    url, headers, body, dispatched = setup_batch(client, monkeypatch, 'independent-race')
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
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(client.post, url + '/batches', headers=headers, json=body) for _ in range(2)]
        responses = [f.result(timeout=30) for f in futures]
    assert [r.status_code for r in responses] == [202, 202], [r.text for r in responses]
    assert responses[0].json() == responses[1].json()
    with SessionLocal() as db:
        batches = db.scalars(select(models.ImageStudioBatch).where(models.ImageStudioBatch.idempotency_key == body['idempotencyKey'])).all()
        jobs = db.scalars(select(models.BackgroundJob).where(models.BackgroundJob.payload['studioSnapshot']['projectId'].as_string() == url.rsplit('/', 1)[-1])).all()
        assert len(batches) == 1 and len(jobs) == 2
        assert {j.id for j in jobs} == {item['jobId'] for item in batches[0].jobs} == set(dispatched)
        assert len(dispatched) == 2


def test_dispatch_exception_after_commit_retains_jobs_and_no_replay_dispatch(client, monkeypatch):
    from app import models
    from app.core import queue
    from app.core.db import SessionLocal
    url, headers, body, dispatched = setup_batch(client, monkeypatch, 'independent-dispatch')
    def fail(job_id, **kwargs):
        dispatched.append(job_id)
        raise RuntimeError('controlled dispatch failure')
    monkeypatch.setattr(queue, 'dispatch', fail)
    first = client.post(url + '/batches', headers=headers, json=body)
    assert first.status_code == 202, first.text
    retry = client.post(url + '/batches', headers=headers, json=body)
    assert retry.status_code == 202 and retry.json() == first.json()
    assert len(dispatched) == 2
    with SessionLocal() as db:
        for item in first.json()['jobs']:
            assert db.get(models.BackgroundJob, item['jobId']).status == 'queued'
