from tests.parity.brand_normalization import normalize_reference_brand
from app.services.wechat_layout_engine import render_banner, render_studio_document


def test_normalization_is_limited_to_known_brand_elements():
    content = '<p>林月半子的AI笔记 点个关注，下一篇见 →</p>'
    assert normalize_reference_brand(content) == content
    unrelated = '<p style="color:#C9643E;">点个关注，下一篇见 →</p>'
    assert normalize_reference_brand(unrelated) == unrelated
    expected = '<p style="margin:8px 0 0;font-size:13px;font-weight:700;color:#C9643E;">点个关注，下一篇见</p>'
    original = expected.replace('下一篇见</p>', '下一篇见 →</p>')
    assert normalize_reference_brand(original) == expected
    assert normalize_reference_brand(original.replace('#C9643E', '#C9643F')) != expected


def test_product_default_brand_is_explicitly_preserved():
    html = render_studio_document('正文', {'outro': 'true'})['html']
    assert 'AI小钥的笔记' in html
    assert '我是AI小钥，教你学会AI,用好AI~' in html
    assert '点个关注，下一篇见</p>' in html
    assert '点个关注，下一篇见 →' not in html
    for style in ('poster', 'card'):
        banner = render_banner({'style': style, style: {}}, theme='orange')['html']
        assert 'AI小钥的笔记' in banner
        assert '林月半子的AI笔记' not in banner
    card = render_banner({'style': 'card', 'card': {}}, theme='orange')['html']
    assert '我是AI小钥，教你学会AI,用好AI~' in card
