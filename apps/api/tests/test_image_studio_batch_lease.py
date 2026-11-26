"""批量生图任务的执行租约与栅栏。

覆盖：租约到期才允许所有者终止、归属校验、失去租约后不开始执行/不落副作用，
以及非批量任务完全不受影响。所有供应商调用均为测试替身。
"""

import io
from datetime import datetime, timedelta, timezone

from PIL import Image
from sqlalchemy import func, select, update

from tests.conftest import login


def _create_batch(client, monkeypatch, *, subject: str):
    from app.core import queue
    from app.services import image_provider

    monkeypatch.setattr(queue, "dispatch", lambda *args, **kwargs: True)
    monkeypatch.setattr(
        image_provider,
        "resolve_image_provider",
        lambda *args: {"modelId": "model-a", "supportedImageSizes": {"3:4": "768x1024"}},
    )
    headers = login(client, subject=subject)
    project = client.post(
        "/api/v1/ai/image-studio/projects", headers=headers, json={"title": subject}
    ).json()
    url = "/api/v1/ai/image-studio/projects/" + project["id"]
    saved = client.put(
        url,
        headers=headers,
        json={
            "title": subject,
            "revision": project["revision"],
            "pages": [{"subject": "猫"}, {"subject": "狗"}],
        },
    ).json()
    response = client.post(
        url + "/batches",
        headers=headers,
        json={
            "revision": saved["revision"],
            "idempotencyKey": subject,
            "pageIds": [page["id"] for page in saved["pages"]],
        },
    )
    assert response.status_code == 202, response.text
    body = response.json()
    return headers, project["id"], body["batchId"], [item["jobId"] for item in body["jobs"]]


def _fail_url(project_id: str, batch_id: str, job_id: str) -> str:
    return (
        "/api/v1/ai/image-studio/projects/"
        f"{project_id}/batches/{batch_id}/jobs/{job_id}/fail"
    )


def _set_job(
    job_id: str,
    *,
    status: str,
    started_at: datetime | None,
    updated_at: datetime | None = None,
) -> None:
    from app import models
    from app.core.db import SessionLocal

    with SessionLocal() as db:
        job = db.get(models.BackgroundJob, job_id)
        assert job is not None
        job.status = status
        job.started_at = started_at
        # 没有心跳的运行中任务，最后活跃时间等于领取时刻。
        if started_at is not None:
            job.updated_at = updated_at or started_at
        db.commit()


def test_owner_can_fail_stuck_batch_job_only_after_lease_expiry(client, monkeypatch):
    from app import models
    from app.core.db import SessionLocal

    headers, project_id, batch_id, job_ids = _create_batch(
        client, monkeypatch, subject="lease-expiry"
    )
    first, second = job_ids
    now = datetime.now(timezone.utc)
    _set_job(first, status="running", started_at=now)
    _set_job(second, status="queued", started_at=None)
    url = _fail_url(project_id, batch_id, first)

    active = client.post(url, headers=headers)
    assert active.status_code == 409, active.text
    assert active.json()["code"] == "lease_active"

    queued = client.post(_fail_url(project_id, batch_id, second), headers=headers)
    assert queued.status_code == 409, queued.text
    assert queued.json()["code"] == "invalid_transition"

    expired_at = now - timedelta(hours=1)
    _set_job(first, status="running", started_at=expired_at)
    failed = client.post(url, headers=headers)
    assert failed.status_code == 200, failed.text
    assert failed.json() == {
        "jobId": first,
        "status": "failed",
        "errorCode": "lease_expired",
    }

    with SessionLocal() as db:
        job = db.get(models.BackgroundJob, first)
        assert job.status == "failed"
        assert job.error_code == "lease_expired"
        assert job.completed_at is not None
        # 栅栏令牌（领取时刻）不被改写，worker 仍可据此判断已失去所有权。
        assert job.started_at.replace(tzinfo=timezone.utc) == expired_at
        # 同批次其他任务保持不变。
        assert db.get(models.BackgroundJob, second).status == "queued"

    again = client.post(url, headers=headers)
    assert again.status_code == 409, again.text
    assert again.json()["code"] == "invalid_transition"


def test_owner_fail_requires_batch_membership_and_ownership(client, monkeypatch):
    from app import models
    from app.core import queue
    from app.core.db import SessionLocal

    headers, project_id, batch_id, job_ids = _create_batch(
        client, monkeypatch, subject="lease-ownership"
    )
    _set_job(job_ids[0], status="running", started_at=datetime.now(timezone.utc) - timedelta(hours=1))

    stranger = login(client, subject="lease-ownership-other")
    foreign = client.post(_fail_url(project_id, batch_id, job_ids[0]), headers=stranger)
    assert foreign.status_code == 404, foreign.text

    unknown = client.post(_fail_url(project_id, batch_id, "missing-job"), headers=headers)
    assert unknown.status_code == 404, unknown.text

    with SessionLocal() as db:
        job = db.get(models.BackgroundJob, job_ids[0])
        assert queue.mark_batch_job_failed_if_lease_expired(
            db, job.id, owner_user_id="intruder"
        ) == "not_found"

        plain = models.BackgroundJob(
            owner_user_id="lease-plain-owner",
            queue="ai-image",
            kind="image-generation",
            payload={"prompt": "no batch"},
            status="running",
            started_at=datetime.now(timezone.utc) - timedelta(hours=1),
        )
        db.add(plain)
        db.commit()
        assert queue.is_batch_image_job(plain) is False
        assert queue.batch_lease_expired(plain) is False
        assert queue.mark_batch_job_failed_if_lease_expired(
            db, plain.id, owner_user_id="lease-plain-owner"
        ) == "not_batch"


def test_worker_refuses_to_start_after_lease_is_lost(client, monkeypatch):
    from app import models
    from app.core import queue
    from app.core.db import SessionLocal
    from app.services import job_runner

    _headers, _project_id, _batch_id, job_ids = _create_batch(
        client, monkeypatch, subject="lease-refuse-start"
    )
    job_id = job_ids[0]
    calls: list[str] = []
    monkeypatch.setattr(
        job_runner, "_execute", lambda db, job: calls.append(job.id) or {"ok": True}
    )

    def owner_fences_during_claim(claimed_job_id: str) -> None:
        with SessionLocal() as db:
            db.execute(
                update(models.BackgroundJob)
                .where(models.BackgroundJob.id == claimed_job_id)
                .values(
                    status="failed",
                    error_code=queue.BATCH_LEASE_EXPIRED_CODE,
                    completed_at=datetime.now(timezone.utc),
                )
            )
            db.commit()

    # 领取与执行之间，所有者完成终止：worker 必须拒绝开始。
    monkeypatch.setattr(queue, "mark_dispatched_done", owner_fences_during_claim)
    job_runner.run_job(job_id)

    assert calls == []
    with SessionLocal() as db:
        assert db.get(models.BackgroundJob, job_id).status == "failed"


def test_worker_discards_paid_result_and_assets_after_lease_is_lost(client, monkeypatch):
    from app import models
    from app.core import queue
    from app.core.db import SessionLocal
    from app.services import image_provider, job_runner

    _headers, _project_id, _batch_id, job_ids = _create_batch(
        client, monkeypatch, subject="lease-no-side-effects"
    )
    job_id = job_ids[0]
    image = io.BytesIO()
    Image.new("RGB", (3, 4)).save(image, format="PNG")
    calls: list[dict] = []

    def generate_and_lose_lease(db, owner_user_id, **kwargs):
        calls.append(kwargs)
        # 模拟供应商调用期间所有者终止任务（同一会话，避免 SQLite 读锁干扰）。
        db.execute(
            update(models.BackgroundJob)
            .where(models.BackgroundJob.id == job_id)
            .values(
                status="failed",
                error_code=queue.BATCH_LEASE_EXPIRED_CODE,
                completed_at=datetime.now(timezone.utc),
            )
        )
        db.commit()
        return [(image.getvalue(), "image/png")]

    monkeypatch.setattr(image_provider, "provider_supports_edits", lambda *args: None)
    monkeypatch.setattr(image_provider, "generate_images", generate_and_lose_lease)

    job_runner.run_job(job_id)

    assert len(calls) == 1
    with SessionLocal() as db:
        job = db.get(models.BackgroundJob, job_id)
        assert job.status == "failed"
        assert job.error_code == "lease_expired"
        assert not job.result
        asset_count = db.scalar(
            select(func.count())
            .select_from(models.Asset)
            .where(models.Asset.owner_user_id == job.owner_user_id)
        )
        assert asset_count == 0


def test_batch_job_succeeds_while_still_holding_lease(client, monkeypatch):
    from app import models
    from app.core.db import SessionLocal
    from app.services import image_provider, job_runner

    _headers, _project_id, _batch_id, job_ids = _create_batch(
        client, monkeypatch, subject="lease-success"
    )
    image = io.BytesIO()
    Image.new("RGB", (3, 4)).save(image, format="PNG")
    monkeypatch.setattr(image_provider, "provider_supports_edits", lambda *args: None)
    monkeypatch.setattr(
        image_provider,
        "generate_images",
        lambda *args, **kwargs: [(image.getvalue(), "image/png")],
    )

    job_runner.run_job(job_ids[0])

    with SessionLocal() as db:
        job = db.get(models.BackgroundJob, job_ids[0])
        assert job.status == "succeeded", job.error_message
        assert job.result["assetIds"]
        asset = db.get(models.Asset, job.result["assetIds"][0])
        assert asset is not None
        assert asset.owner_user_id == job.owner_user_id


def test_non_batch_job_path_is_unchanged(client, monkeypatch):
    from app import models
    from app.core.db import SessionLocal
    from app.services import job_runner

    with SessionLocal() as db:
        job = models.BackgroundJob(
            owner_user_id="lease-non-batch-owner",
            queue="ai-image",
            kind="image-generation",
            # 单页任务同样带 studioSnapshot，但没有 batchId。
            payload={"prompt": "single", "studioSnapshot": {"projectId": "p", "pageId": "pg"}},
            status="queued",
        )
        db.add(job)
        db.commit()
        job_id = job.id

    monkeypatch.setattr(job_runner, "_execute", lambda db, job: {"ok": True})
    job_runner.run_job(job_id)

    with SessionLocal() as db:
        job = db.get(models.BackgroundJob, job_id)
        assert job.status == "succeeded"
        assert job.result == {"ok": True}


def test_batch_lease_boundary_and_missing_started_at():
    from app import models
    from app.core import queue

    now = datetime.now(timezone.utc)
    started = now - timedelta(seconds=10)
    job = models.BackgroundJob(
        owner_user_id="lease-boundary",
        queue="ai-image",
        kind="image-generation",
        payload={"studioSnapshot": {"batchId": "batch-1"}},
        status="running",
        started_at=started,
    )
    assert queue.is_batch_image_job(job) is True
    assert queue.batch_lease_expired(job, lease_seconds=5, now=now) is True
    assert queue.batch_lease_expired(job, lease_seconds=60, now=now) is False
    assert queue.batch_lease_expires_at(job, lease_seconds=5) == started + timedelta(seconds=5)

    unclaimed = models.BackgroundJob(
        owner_user_id="lease-boundary",
        queue="ai-image",
        kind="image-generation",
        payload={"studioSnapshot": {"batchId": "batch-1"}},
        status="running",
        started_at=None,
    )
    assert queue.batch_lease_expires_at(unclaimed) is None
    assert queue.batch_lease_expired(unclaimed) is False


def test_heartbeat_extends_lease_and_blocks_termination(client, monkeypatch):
    """worker 活着并心跳时，即使领取很久，所有者也不能终止。"""
    from app import models
    from app.core import queue
    from app.core.db import SessionLocal

    headers, project_id, batch_id, job_ids = _create_batch(
        client, monkeypatch, subject="lease-heartbeat"
    )
    job_id = job_ids[0]
    started = datetime.now(timezone.utc) - timedelta(hours=1)
    _set_job(job_id, status="running", started_at=started)
    with SessionLocal() as db:
        assert queue.batch_lease_expired(db.get(models.BackgroundJob, job_id)) is True

    assert queue.heartbeat_batch_job(job_id, started_at=started) is True
    with SessionLocal() as db:
        job = db.get(models.BackgroundJob, job_id)
        assert queue.batch_lease_expired(job) is False
        assert queue.batch_lease_expires_at(job) > datetime.now(timezone.utc)

    response = client.post(_fail_url(project_id, batch_id, job_id), headers=headers)
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "lease_active"


def test_heartbeat_stops_for_other_claim_or_finished_job(client, monkeypatch):
    """心跳只在仍持有同一领取令牌且状态 running 时续约。"""
    from app.core import queue

    _headers, _project_id, _batch_id, job_ids = _create_batch(
        client, monkeypatch, subject="lease-heartbeat-fence"
    )
    job_id = job_ids[0]
    started = datetime.now(timezone.utc) - timedelta(hours=1)
    _set_job(job_id, status="running", started_at=started)

    assert queue.heartbeat_batch_job(job_id, started_at=started - timedelta(seconds=1)) is False
    _set_job(job_id, status="failed", started_at=started)
    assert queue.heartbeat_batch_job(job_id, started_at=started) is False


def test_runner_heartbeats_while_batch_provider_call_is_slow(client, monkeypatch):
    """执行器在批量任务运行期间持续续约，而不是只在领取时更新一次。"""
    import time as time_module
    from types import SimpleNamespace

    from app.core import queue
    from app.services import image_provider, job_runner

    _headers, _project_id, _batch_id, job_ids = _create_batch(
        client, monkeypatch, subject="lease-runner-heartbeat"
    )
    real_settings = job_runner.get_settings()
    monkeypatch.setattr(
        job_runner,
        "get_settings",
        lambda: SimpleNamespace(**{**real_settings.model_dump(), "job_lease_seconds": 3}),
    )
    beats: list[str] = []
    original = queue.heartbeat_batch_job
    monkeypatch.setattr(
        queue,
        "heartbeat_batch_job",
        lambda job_id, **kwargs: beats.append(job_id) or original(job_id, **kwargs),
    )
    image = io.BytesIO()
    Image.new("RGB", (3, 4)).save(image, format="PNG")

    def slow_generate(*args, **kwargs):
        time_module.sleep(1.6)
        return [(image.getvalue(), "image/png")]

    monkeypatch.setattr(image_provider, "provider_supports_edits", lambda *args: None)
    monkeypatch.setattr(image_provider, "generate_images", slow_generate)

    job_runner.run_job(job_ids[0])

    assert beats == [job_ids[0]]
