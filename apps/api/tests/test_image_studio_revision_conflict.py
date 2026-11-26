"""生图项目的版本冲突保护。

保存、单页生成和批量提交都以项目版本做 CAS：拿着旧版本提交必须被拒绝，
且已保存的新内容不被覆盖。这些是按“A 打开 → B 保存 → A 保存”的乱序场景写的。
"""

from tests.conftest import login


def _new_project(client, *, subject: str):
    headers = login(client, subject=subject)
    project = client.post(
        "/api/v1/ai/image-studio/projects", headers=headers, json={"title": subject}
    ).json()
    return headers, project


def _save(client, headers, project_id: str, *, revision: int, title: str, pages):
    return client.put(
        f"/api/v1/ai/image-studio/projects/{project_id}",
        headers=headers,
        json={"title": title, "revision": revision, "pages": pages},
    )


def test_stale_save_is_rejected_without_overwriting(client):
    headers, project = _new_project(client, subject="studio-conflict-save")
    url = "/api/v1/ai/image-studio/projects/" + project["id"]
    first = _save(
        client, headers, project["id"], revision=project["revision"],
        title="B 的版本", pages=[{"subject": "B 的页面"}],
    )
    assert first.status_code == 200, first.text
    assert first.json()["revision"] == project["revision"] + 1

    stale = _save(
        client, headers, project["id"], revision=project["revision"],
        title="A 的过期版本", pages=[{"subject": "A 的页面"}],
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["code"] == "revision_conflict"

    current = client.get(url, headers=headers).json()
    assert current["title"] == "B 的版本"
    assert [page["subject"] for page in current["pages"]] == ["B 的页面"]
    assert current["revision"] == project["revision"] + 1


def test_reload_then_retry_after_conflict_succeeds(client):
    headers, project = _new_project(client, subject="studio-conflict-reload")
    first = _save(
        client, headers, project["id"], revision=project["revision"],
        title="A 草稿", pages=[{"subject": "第一版"}],
    ).json()

    # B 抢先保存，A 手里的第一版随即过期。
    second = _save(
        client, headers, project["id"], revision=first["revision"],
        title="B 草稿", pages=[{"subject": "第二版"}],
    ).json()
    rejected = _save(
        client, headers, project["id"], revision=first["revision"],
        title="A 覆盖", pages=[{"subject": "A 的旧内容"}],
    )
    assert rejected.status_code == 409, rejected.text

    # 重新加载到 B 的版本后再提交，成功且不会丢 B 的内容。
    retried = _save(
        client, headers, project["id"], revision=second["revision"],
        title="B 定稿", pages=second["pages"],
    )
    assert retried.status_code == 200, retried.text
    assert retried.json()["revision"] == second["revision"] + 1
    assert retried.json()["title"] == "B 定稿"


def test_stale_page_generation_is_rejected_before_any_job(client):
    from sqlalchemy import func, select

    from app import models
    from app.core.db import SessionLocal

    headers, project = _new_project(client, subject="studio-conflict-generate")
    saved = _save(
        client, headers, project["id"], revision=project["revision"],
        title="生成页", pages=[{"subject": "猫"}],
    ).json()
    page_id = saved["pages"][0]["id"]

    stale = client.post(
        f"/api/v1/ai/image-studio/projects/{project['id']}/pages/{page_id}/generate",
        headers=headers,
        json={"revision": project["revision"], "aspectRatio": "3:4"},
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["code"] == "revision_conflict"

    snapshot = models.BackgroundJob.payload["studioSnapshot"]
    with SessionLocal() as db:
        count = db.scalar(
            select(func.count())
            .select_from(models.BackgroundJob)
            .where(snapshot["projectId"].as_string() == project["id"])
        )
    assert count == 0


def test_stale_batch_is_rejected_and_creates_no_batch(client):
    from sqlalchemy import func, select

    from app import models
    from app.core.db import SessionLocal

    headers, project = _new_project(client, subject="studio-conflict-batch")
    saved = _save(
        client, headers, project["id"], revision=project["revision"],
        title="批次页", pages=[{"subject": "猫"}, {"subject": "狗"}],
    ).json()

    stale = client.post(
        f"/api/v1/ai/image-studio/projects/{project['id']}/batches",
        headers=headers,
        json={
            "revision": project["revision"],
            "idempotencyKey": "conflict-batch",
            "pageIds": [page["id"] for page in saved["pages"]],
        },
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["code"] == "revision_conflict"

    snapshot = models.BackgroundJob.payload["studioSnapshot"]
    with SessionLocal() as db:
        batches = db.scalar(
            select(func.count())
            .select_from(models.ImageStudioBatch)
            .where(models.ImageStudioBatch.project_id == project["id"])
        )
        jobs = db.scalar(
            select(func.count())
            .select_from(models.BackgroundJob)
            .where(snapshot["projectId"].as_string() == project["id"])
        )
    assert batches == 0
    assert jobs == 0
