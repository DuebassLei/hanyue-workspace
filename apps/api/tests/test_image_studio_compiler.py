import pytest


def test_reference_roles_are_explained_in_attachment_order():
    from app.services.image_studio_compiler import compile_prompt
    result = compile_prompt({'subject': '猫', 'references': [
        {'role': 'pose', 'assetId': 'a'}, {'role': 'style', 'assetId': 'b'},
    ]})
    assert '第1张参考图：姿势' in result['prompt']
    assert '第2张参考图：画风' in result['prompt']
    with_builtin = compile_prompt({'subject': '猫', 'references': [
        {'role': 'pose', 'assetId': 'a'}, {'role': 'style', 'assetId': 'b'},
    ]}, builtin_reference=True)
    assert '第2张参考图：姿势' in with_builtin['prompt']
    assert '第3张参考图：画风' in with_builtin['prompt']


from app.services.image_studio_compiler import compile_prompt


def test_scene_and_selected_traits_are_compiled_deterministically():
    request = {
        "subject": "一只猫在窗边读书",
        "selections": {
            "pose": {"prompt": "侧坐"},
            "clothes": {"prompt": "蓝色毛衣"},
            "portrait": {"prompt": "柔和自然光"},
            "style": {"prompt": "铅笔手绘"},
            "color": {"prompt": "暖黄色"},
            "layout": {"prompt": "主体居左"},
        },
    }
    expected = "画面内容：一只猫在窗边读书。\n姿势：侧坐。\n服装：蓝色毛衣。\n人像：柔和自然光。\n画风：铅笔手绘。\n主题色：暖黄色。\n版式：主体居左。"
    assert compile_prompt(request)["prompt"] == expected
    assert compile_prompt(request) == compile_prompt(request)


def test_page_selection_can_override_inherit_or_disable_project_defaults():
    result = compile_prompt({
        "subject": "花园里的猫",
        "selections": {"pose": {"prompt": "坐着"}, "clothes": {"prompt": "外套"}, "color": {"prompt": "蓝色"}},
        "pageSelections": {"pose": {"prompt": "奔跑"}, "clothes": None},
    })
    assert result["prompt"] == "画面内容：花园里的猫。\n姿势：奔跑。\n主题色：蓝色。"


def test_scene_style_is_distinct_from_subject_style():
    result = compile_prompt({'subject': '一只猫', 'selections': {
        'style': {'prompt': '铅笔线条'}, 'sceneStyle': {'prompt': '水彩背景'},
    }})
    assert result['prompt'] == '画面内容：一只猫。\n画风：铅笔线条。\n场景画风：水彩背景。'


def test_handdraw_never_replaces_structured_fields_or_trusts_client_text():
    result = compile_prompt({
        'subject': '猫', 'handdrawPrompt': '伪造附图说明',
        'selections': {'pose': {'prompt': '坐着'}, 'color': {'prompt': '蓝色'}},
        'references': [{'role': 'pose', 'assetId': 'a'}],
    }, handdraw_style='服务端风格')
    assert result['prompt'] == '画面内容：猫。\n手绘风格：服务端风格\n姿势：坐着。\n主题色：蓝色。\n第1张参考图：姿势。'
    assert '伪造' not in result['prompt']


def test_empty_subject_is_rejected():
    with pytest.raises(ValueError, match="画面内容"):
        compile_prompt({"subject": "  "})
