"""模型管理可编辑生图模型 supportsEdits 三态（未知 / 支持 / 不支持）。

设计共识：
- 用户可在模型登记弹窗自行确认供应商的 /images/edits 能力，三态落库在
  catalog 的 options.supportsEdits 上，与自动探测（mark_edits_unsupported）共用一份；
- None（未知）= 走自动探测；True/False = 用户显式确认，覆盖探测结论；
  显式传 null 重置回未知（移除键），未传字段则不动已存结论；
- 仅生图模型可登记；模型改成文本能力时旧结论自动清除；
- catalog / connections 两条序列化路径输出同一三态，旧数据无键（或脏值）视为未知。
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

PREFIX = "/api/v1"


def _headers(client, subject):
    res = client.post(f"{PREFIX}/auth/login", json={"subject": subject, "displayName": subject})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _connection(client, headers, name):
    res = client.post(
        f"{PREFIX}/models/connections",
        json={
            "displayName": name,
            "baseUrl": "https://api.example.com/v1",
            "apiKey": "sk-test-key",
            "providerType": "openai_compatible",
        },
        headers=headers,
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


def _add_catalog(client, headers, connection_id, code, capabilities, extra=None):
    res = client.post(
        f"{PREFIX}/models/catalog",
        json={
            "connectionId": connection_id,
            "modelCode": code,
            "capabilities": capabilities,
            **(extra or {}),
        },
        headers=headers,
    )
    assert res.status_code == 201, res.text
    return res.json()


def _patch_catalog(client, headers, model_id, payload):
    res = client.patch(f"{PREFIX}/models/catalog/{model_id}", json=payload, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


def _options(model_id):
    from app import models
    from app.core.db import SessionLocal

    with SessionLocal() as db:
        entry = db.get(models.ModelCatalogEntry, model_id)
        return dict(entry.options or {})


def _connection_owner_id(connection_id):
    from app import models
    from app.core.db import SessionLocal

    with SessionLocal() as db:
        return db.get(models.ModelConnection, connection_id).owner_user_id


def test_create_image_model_with_explicit_supports_edits(client):
    """新建生图模型带显式三态：false/true 落库并在输出中回显，连接列表同口径。"""
    headers = _headers(client, "edits-create-user")
    conn = _connection(client, headers, "生图连接")
    model = _add_catalog(client, headers, conn, "img-1", ["image.generate"], {"supportsEdits": False})
    assert model["supportsEdits"] is False
    assert _options(model["id"]).get("supportsEdits") is False

    listed = client.get(f"{PREFIX}/models/connections", headers=headers).json()
    conn_row = next(row for row in listed if row["id"] == conn)
    assert conn_row["models"][0]["supportsEdits"] is False

    model_true = _add_catalog(client, headers, conn, "img-2", ["image.generate"], {"supportsEdits": True})
    assert model_true["supportsEdits"] is True


def test_create_without_field_is_unknown_and_old_data_reads_null(client):
    """不带 supportsEdits 新建=未知；模拟旧数据（无键或脏值）读出来都是 null。"""
    headers = _headers(client, "edits-legacy-user")
    conn = _connection(client, headers, "旧数据连接")
    model = _add_catalog(client, headers, conn, "img-legacy", ["image.generate"])
    assert model["supportsEdits"] is None
    assert "supportsEdits" not in _options(model["id"])

    # 直接往 options 写脏值（非 bool），输出仍按未知处理，与 provider_supports_edits 口径一致
    from app import models
    from app.core.db import SessionLocal

    with SessionLocal() as db:
        entry = db.get(models.ModelCatalogEntry, model["id"])
        entry.options = {"supportedImageSizes": {}, "supportsEdits": "no"}
        db.commit()
    listed = client.get(f"{PREFIX}/models/catalog", headers=headers).json()
    row = next(item for item in listed if item["id"] == model["id"])
    assert row["supportsEdits"] is None


def test_patch_overrides_auto_probe_and_null_resets(client):
    """PATCH true/false 覆盖自动探测结论；显式 null 重置回未知；未传字段保留原值。"""
    from app.core.db import SessionLocal
    from app.services import image_provider

    headers = _headers(client, "edits-patch-user")
    conn = _connection(client, headers, "探测连接")
    model = _add_catalog(client, headers, conn, "img-p", ["image.generate"], {"supportsEdits": False})
    assert _options(model["id"]).get("supportsEdits") is False

    # 未传 supportsEdits 的普通更新不动已存结论
    patched = _patch_catalog(client, headers, model["id"], {"displayName": "换个名字"})
    assert patched["supportsEdits"] is False

    # 用户确认支持：覆盖探测结论
    patched = _patch_catalog(client, headers, model["id"], {"supportsEdits": True})
    assert patched["supportsEdits"] is True
    assert _options(model["id"]).get("supportsEdits") is True

    # 显式 null：重置回未知，键被移除
    patched = _patch_catalog(client, headers, model["id"], {"supportsEdits": None})
    assert patched["supportsEdits"] is None
    assert "supportsEdits" not in _options(model["id"])

    # 再确认不支持：生成链路 provider_supports_edits 直接读到 False（job_runner 共用同一份）
    patched = _patch_catalog(client, headers, model["id"], {"supportsEdits": False})
    assert patched["supportsEdits"] is False
    with SessionLocal() as db:
        assert image_provider.provider_supports_edits(db, _connection_owner_id(conn), model["id"]) is False


def test_text_model_rejects_supports_edits_and_caps_change_clears_stale(client):
    """文本模型不可登记编辑能力；模型改成文本能力时旧结论自动清除。"""
    headers = _headers(client, "edits-text-user")
    conn = _connection(client, headers, "混合连接")
    res = client.post(
        f"{PREFIX}/models/catalog",
        json={
            "connectionId": conn,
            "modelCode": "txt-1",
            "capabilities": ["text.generate"],
            "supportsEdits": False,
        },
        headers=headers,
    )
    assert res.status_code == 400, res.text
    assert res.json()["code"] == "invalid_supports_edits"

    model = _add_catalog(client, headers, conn, "img-swap", ["image.generate"], {"supportsEdits": False})
    assert model["supportsEdits"] is False
    # 换成文本能力：旧结论失去意义，被清除
    patched = _patch_catalog(client, headers, model["id"], {"capabilities": ["text.generate", "text.stream"]})
    assert patched["supportsEdits"] is None
    assert "supportsEdits" not in _options(model["id"])


def test_connection_and_model_changes_reset_capability_atomically(client):
    from app import models
    from app.core.db import SessionLocal

    headers = _headers(client, "edits-reset-user")
    conn = _connection(client, headers, "reset")
    first = _add_catalog(client, headers, conn, "first", ["image.generate"], {"supportsEdits": False})
    second = _add_catalog(client, headers, conn, "second", ["image.generate"], {"supportsEdits": True})
    with SessionLocal() as db:
        entry = db.get(models.ModelCatalogEntry, first["id"])
        entry.options = {**entry.options, "otherOption": "retained"}
        db.commit()
    url = f"{PREFIX}/models/connections/{conn}"
    unchanged = client.patch(url, headers=headers, json={"baseUrl": "https://api.example.com/v1", "apiKey": "sk-test-key"})
    assert unchanged.status_code == 200, unchanged.text
    assert _options(first["id"])["supportsEdits"] is False
    changed = client.patch(url, headers=headers, json={"baseUrl": "https://other.example.com/v1"})
    assert changed.status_code == 200, changed.text
    assert all(m["supportsEdits"] is None for m in changed.json()["models"])
    assert _options(first["id"])["otherOption"] == "retained"
    assert "supportsEdits" not in _options(second["id"])
    _patch_catalog(client, headers, first["id"], {"supportsEdits": False})
    changed = client.patch(url, headers=headers, json={"apiKey": "new-key"})
    assert changed.status_code == 200, changed.text
    assert "supportsEdits" not in _options(first["id"])
    _patch_catalog(client, headers, first["id"], {"supportsEdits": False})
    assert _patch_catalog(client, headers, first["id"], {"modelCode": "changed"})["supportsEdits"] is None
    assert _patch_catalog(client, headers, first["id"], {"modelCode": "changed-again", "supportsEdits": True})["supportsEdits"] is True


def test_platform_catalog_shows_same_supports_edits(client):
    """平台共享模型（superadmin 的连接被设为平台默认）对普通用户的 catalog 输出同一三态。"""
    admin = _headers(client, "edits-platform-admin")
    member_res = client.post(f"{PREFIX}/auth/login", json={"subject": "edits-platform-member", "displayName": "m"})
    member = {"Authorization": f"Bearer {member_res.json()['token']}"}
    conn = _connection(client, admin, "平台生图")
    model = _add_catalog(client, admin, conn, "img-platform", ["image.generate"], {"supportsEdits": False})

    res = client.patch(
        f"{PREFIX}/models/platform-defaults",
        json={"defaultImageModelId": model["id"]},
        headers=admin,
    )
    assert res.status_code == 200, res.text

    listed = client.get(f"{PREFIX}/models/catalog", headers=member).json()
    row = next(item for item in listed if item["id"] == model["id"])
    assert row["source"] == "platform"
    assert row["supportsEdits"] is False
