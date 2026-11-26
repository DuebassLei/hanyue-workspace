"""负向词 / seed 从 HTTP 入队到任务 payload 的贯通（地基 §5 最后一环）。

旧 `/ai/image-generations` 已退役；这里验证工作台入口 `POST /ai/image-studio/generations`
把 `scene.negativePrompt` / `scene.seed` 原样带进任务 payload，执行器据此透传供应商。
"""

from __future__ import annotations

PREFIX = "/api/v1"


def _provider(monkeypatch):
    from app.services import image_provider

    monkeypatch.setattr(image_provider, "resolve_image_provider", lambda *args: {
        "modelId": "model-a", "supportedImageSizes": {"3:4": "768x1024"},
    })


def test_negative_prompt_and_seed_are_enqueued(client, monkeypatch):
    from app import models
    from app.core.db import SessionLocal
    from tests.conftest import login

    _provider(monkeypatch)
    headers = login(client, subject="negative-pipeline")
    res = client.post(
        f"{PREFIX}/ai/image-studio/generations",
        json={"scene": {"subject": "一只猫", "negativePrompt": "低清, 水印", "seed": 12345}, "count": 1},
        headers=headers,
    )
    assert res.status_code == 202, res.text
    job_id = res.json()["jobId"]

    # 直接读任务行：无论本地线程池是否已把任务跑失败，入队 payload 都应保留这两个键。
    with SessionLocal() as db:
        job = db.get(models.BackgroundJob, job_id)
        assert job is not None
        assert job.payload["negativePrompt"] == "低清, 水印"
        assert job.payload["seed"] == 12345
        assert job.payload["studioSnapshot"]["scene"]["negativePrompt"] == "低清, 水印"


def test_negative_prompt_and_seed_default_to_none(client, monkeypatch):
    from app import models
    from app.core.db import SessionLocal
    from tests.conftest import login

    _provider(monkeypatch)
    headers = login(client, subject="negative-pipeline-default")
    res = client.post(
        f"{PREFIX}/ai/image-studio/generations", json={"scene": {"subject": "一只猫"}, "count": 1}, headers=headers
    )
    assert res.status_code == 202, res.text
    with SessionLocal() as db:
        job = db.get(models.BackgroundJob, res.json()["jobId"])
        assert job is not None
        assert job.payload["negativePrompt"] is None
        assert job.payload["seed"] is None
