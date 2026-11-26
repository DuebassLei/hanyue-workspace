"""批量生图的批次内并发上限。

一个批次只允许有限个成员同时占用执行槽，其余按顺序排队；成员落定后只释放
它自己那一个槽，绝不让整批任务同时打满供应商或线程池。故障恢复补投同样受
上限约束。所有供应商调用均为测试替身。
"""

from datetime import datetime, timedelta, timezone

import pytest

from tests.conftest import login

CAP = 2


@pytest.fixture(autouse=True)
def _isolate_inflight():
    """测试替身会写入进程内在跑集合，结束后恢复，避免污染其他用例。"""
    from app.core import queue

    with queue._INFLIGHT_LOCK:
        before = set(queue._INFLIGHT)
    yield
    with queue._INFLIGHT_LOCK:
        queue._INFLIGHT.clear()
        queue._INFLIGHT.update(before)


def _make_batch(client, monkeypatch, *, subject: str, pages: int):
    """建一个 pages 页的批次，返回 (headers, project_id, batch_id, job_ids, dispatched)。"""
    from app.core import queue
    from app.services import image_provider

    dispatched: list[str] = []

    def fake_dispatch(job_id, **kwargs):
        # 与真实 dispatch 一致：投递即占用一个进程内槽位，直到执行器收尾。
        dispatched.append(job_id)
        with queue._INFLIGHT_LOCK:
            queue._INFLIGHT.add(job_id)
        return True

    monkeypatch.setattr(queue, "dispatch", fake_dispatch)
    monkeypatch.setattr(
        image_provider,
        "resolve_image_provider",
        lambda *args, **kwargs: {
            "modelId": "model-a",
            "supportedImageSizes": {"3:4": "768x1024"},
        },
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
            "pages": [{"subject": f"第{index + 1}页"} for index in range(pages)],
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
    return (
        headers,
        project["id"],
        body["batchId"],
        [item["jobId"] for item in body["jobs"]],
        dispatched,
    )


def _set_status(
    job_id: str,
    status: str,
    *,
    created_at: datetime | None = None,
    started_at: datetime | None = None,
    updated_at: datetime | None = None,
) -> None:
    from app import models
    from app.core.db import SessionLocal

    with SessionLocal() as db:
        job = db.get(models.BackgroundJob, job_id)
        assert job is not None
        job.status = status
        if status == "running":
            job.started_at = started_at or datetime.now(timezone.utc)
        if created_at is not None:
            job.created_at = created_at
        if updated_at is not None:
            job.updated_at = updated_at
        db.commit()


def _finish(job_id: str, status: str = "succeeded", *, created_at=None) -> None:
    """模拟执行器收尾：落终态并从进程内在跑集合移除（真实路径由 _run 完成）。"""
    from app.core import queue

    _set_status(job_id, status, created_at=created_at)
    with queue._INFLIGHT_LOCK:
        queue._INFLIGHT.discard(job_id)


def test_batch_creation_dispatches_only_up_to_concurrency_cap(client, monkeypatch):
    _headers, _project_id, _batch_id, job_ids, dispatched = _make_batch(
        client, monkeypatch, subject="cap-create", pages=5
    )

    assert dispatched == job_ids[:CAP]


def test_dispatch_fills_free_slots_and_never_exceeds_cap(client, monkeypatch):
    from app.core import queue

    _headers, _project_id, batch_id, job_ids, dispatched = _make_batch(
        client, monkeypatch, subject="cap-free-slots", pages=5
    )
    _set_status(job_ids[0], "running")
    _set_status(job_ids[1], "running")

    # 两个槽都在跑：补投必须无动作。
    assert queue.dispatch_batch_members(batch_id) == []
    assert dispatched == job_ids[:CAP]

    # 一个成员落定后只多释放一个槽。
    _finish(job_ids[0])
    assert queue.dispatch_batch_members(batch_id) == [job_ids[2]]
    assert dispatched == job_ids[: CAP + 1]

    # 再跑一次也不会因为排队成员还多就超额补投。
    assert queue.dispatch_batch_members(batch_id) == []


def test_runner_releases_the_finished_job_slot_automatically(client, monkeypatch):
    from app import models
    from app.core import queue
    from app.core.db import SessionLocal
    from app.services import job_runner

    _headers, _project_id, _batch_id, job_ids, dispatched = _make_batch(
        client, monkeypatch, subject="cap-runner-release", pages=3
    )
    # 另一个槽仍被占用，模拟同一进程里另一个正在执行的成员。
    _set_status(job_ids[1], "running")
    monkeypatch.setattr(job_runner, "_execute", lambda db, job: {"ok": True})

    job_runner.run_job(job_ids[0])

    with SessionLocal() as db:
        assert db.get(models.BackgroundJob, job_ids[0]).status == "succeeded"
    assert dispatched == [job_ids[0], job_ids[1], job_ids[2]]


def test_manual_termination_releases_the_slot(client, monkeypatch):
    """所有者终止卡住的成员后，它占的槽位应立即让给下一个排队成员。"""
    headers, project_id, batch_id, job_ids, dispatched = _make_batch(
        client, monkeypatch, subject="cap-terminate", pages=3
    )
    expired = datetime.now(timezone.utc) - timedelta(hours=1)
    _set_status(job_ids[0], "running", started_at=expired, updated_at=expired)

    response = client.post(
        f"/api/v1/ai/image-studio/projects/{project_id}/batches/{batch_id}"
        f"/jobs/{job_ids[0]}/fail",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["errorCode"] == "lease_expired"
    assert dispatched == [job_ids[0], job_ids[1], job_ids[2]]


def test_recovery_respects_concurrency_cap(client, monkeypatch):
    from app.core import queue

    _headers, _project_id, _batch_id, job_ids, dispatched = _make_batch(
        client, monkeypatch, subject="cap-recovery", pages=4
    )
    old = datetime.now(timezone.utc) - timedelta(minutes=5)
    _finish(job_ids[0], created_at=old)
    _set_status(job_ids[1], "running", created_at=old)
    _set_status(job_ids[2], "queued", created_at=old)
    _set_status(job_ids[3], "queued", created_at=old)

    # 只有一个空槽：本批次只补投最早的排队成员，而不是整批重投。
    # 会话级共享库里还有其他用例遗留的批次，恢复扫描是全局的，这里只对本批次断言。
    before = list(dispatched)
    queue.recover_batch_pending()
    mine = [job_id for job_id in dispatched if job_id in job_ids and job_id not in before]
    assert mine == [job_ids[2]]

    # 第二批成员已在执行，槽位占满后恢复扫描不得再给本批次补投。
    _set_status(job_ids[2], "running")
    before = list(dispatched)
    queue.recover_batch_pending()
    assert [job_id for job_id in dispatched if job_id in job_ids and job_id not in before] == []
