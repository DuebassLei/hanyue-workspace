import pytest

from app.services.image_studio_catalog import list_catalog


KINDS = ("pose", "clothes", "portrait", "style", "sceneStyle", "color", "layout")
LEGACY = {
    "pose": {"sitting": ("自然坐姿", "自然坐姿，身体放松"), "standing": ("自然站姿", "自然站姿，身体放松")},
    "clothes": {"casual": ("休闲服", "简洁舒适的休闲服装"), "formal": ("正式服装", "整洁的正式服装")},
    "portrait": {"soft-light": ("柔光人像", "柔和自然光的人像"), "environmental": ("环境人像", "人物与环境共同叙事")},
    "style": {"pencil": ("铅笔手绘", "细腻的铅笔线条与纸张肌理"), "watercolor": ("水彩", "透明水彩笔触与柔和色彩")},
    "color": {"warm": ("暖色", "温暖的黄色与橙色色调"), "cool": ("冷色", "清爽的蓝绿色调")},
    "layout": {"center": ("居中构图", "主体居中，四周留有呼吸空间"), "left": ("主体居左", "主体位于左侧，右侧保留留白")},
}


@pytest.mark.parametrize("kind", KINDS)
def test_catalog_identity_and_integrity(kind):
    items = list_catalog(kind)
    assert len(items) >= 10
    assert len({item["id"] for item in items}) == len(items)
    assert len({item["name"] for item in items}) == len(items)
    assert len({item["prompt"] for item in items}) == len(items)
    for item in items:
        assert set(item) == {"id", "kind", "name", "prompt", "source", "referenceAvailable"}
        assert item["id"].startswith(f"builtin:{kind}:")
        assert item["kind"] == kind
        assert item["name"].strip() and item["prompt"].strip()
        assert item["source"] == "original-text"
        assert item["referenceAvailable"] is False


def test_legacy_ids_and_payloads_remain_stable():
    for kind, entries in LEGACY.items():
        by_id = {item["id"]: item for item in list_catalog(kind)}
        for key, (name, prompt) in entries.items():
            item = by_id[f"builtin:{kind}:{key}"]
            assert (item["name"], item["prompt"]) == (name, prompt)


def test_scene_style_alias_has_distinct_ids_and_matching_content():
    styles = list_catalog("style")
    scenes = list_catalog("sceneStyle")
    assert [(x["name"], x["prompt"]) for x in scenes] == [(x["name"], x["prompt"]) for x in styles]
    assert {x["id"] for x in scenes}.isdisjoint(x["id"] for x in styles)


@pytest.mark.parametrize("kind", KINDS)
def test_search_filters_name_and_prompt_with_whitespace_and_casefold(kind):
    items = list_catalog(kind)
    item = items[-1]
    assert item in list_catalog(kind, f"  {item['name']}  ")
    assert item in list_catalog(kind, item["prompt"])
    assert list_catalog(kind, "不存在的搜索词") == []
    assert list_catalog(kind, "  ") == items


def test_search_casefold():
    # Injecting data avoids requiring English in any authored preset.
    from app.services import image_studio_catalog as catalog

    original = catalog._ENTRIES["pose"]
    try:
        catalog._ENTRIES["pose"] = original + (("case-test", "Test Name", "Prompt TEXT"),)
        assert list_catalog("pose", " test name ")[-1]["id"] == "builtin:pose:case-test"
        assert list_catalog("pose", "prompt text")[-1]["id"] == "builtin:pose:case-test"
    finally:
        catalog._ENTRIES["pose"] = original
