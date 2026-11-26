"""Normalize only intentional reference-brand defaults for differential tests.

Production HTML is never modified. Restrict substitutions to the generated author
and call-to-action elements, not arbitrary occurrences in article content.
"""
import re

_REFERENCE_AUTHOR = '林月半子的AI笔记'
_PROJECT_AUTHOR = 'AI小钥的笔记'
_REFERENCE_SLOGAN = '我是林月半子，教你用AI干掉90%的重复劳动'
_PROJECT_SLOGAN = '我是AI小钥，教你学会AI,用好AI~'
_REFERENCE_CTA = '点个关注，下一篇见 →'
_PROJECT_CTA = '点个关注，下一篇见'


def normalize_reference_brand(html: str) -> str:
    # Author card paragraphs and SVG text have distinct generated style markers.
    rules = (
        (r'(<p style="margin:0;font-size:17px;font-weight:800;color:#111827;">)', _REFERENCE_AUTHOR, _PROJECT_AUTHOR, '</p>'),
        (r'(<p style="margin:4px 0 0;font-size:13px;line-height:1\.7;color:#6B7280;">)', _REFERENCE_SLOGAN, _PROJECT_SLOGAN, '</p>'),
        (r'(<p style="margin:8px 0 0;font-size:13px;font-weight:700;color:#[0-9A-Fa-f]{6};">)', _REFERENCE_CTA, _PROJECT_CTA, '</p>'),
        (r'(<span style="display:inline-block;color:#[0-9A-Fa-f]{6};font-size:12px;font-weight:800;letter-spacing:0\.5px;padding:5px 12px;border-radius:20px;border:1px solid #[0-9A-Fa-f]{6};">)', _REFERENCE_CTA, _PROJECT_CTA, '</span>'),
        (r'(<text [^>]*fill="#(?:111827|1F2937)" text-anchor="start">)', _REFERENCE_AUTHOR, _PROJECT_AUTHOR, '</text>'),
        (r'(<text [^>]*fill="#9CA3AF" text-anchor="start">)', _REFERENCE_SLOGAN, _PROJECT_SLOGAN, '</text>'),
    )
    for prefix, original, replacement, suffix in rules:
        html = re.sub(prefix + re.escape(original + suffix), lambda m: m.group(1) + replacement + suffix, html)
    return html
