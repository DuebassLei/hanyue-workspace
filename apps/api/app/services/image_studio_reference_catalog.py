"""Local reference catalog. Only manifest-listed local thumbnails are served."""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path, PurePosixPath

from .image_studio_catalog import list_catalog

PACK = Path(__file__).resolve().parents[1] / "resources" / "image-studio-reference"
SOURCES = {
    "pose": (("gallery/data/pose-zh.json", "gallery", "姿势名称"),),
    "clothes": (("gallery/data/costume-zh.json", "gallery", "服装名称"), ("gallery/data/costume-anime-zh.json", "gallery", "服装名称")),
    "portrait": (("gallery/data/portrait-zh.json", "gallery", "标题"),),
    "style": (("assets/styles.json", "assets", "name"),),
    "sceneStyle": (("assets/styles.json", "assets", "name"),),
    "color": (("assets/colors.json", "assets", "name"),),
    "layout": (("assets/layouts.json", "assets", "name"),),
}


@lru_cache(maxsize=1)
def _load():
    rows = {kind: [] for kind in SOURCES}
    thumbnails = {}
    manifest = PACK / "MANIFEST.json"
    if not manifest.is_file():
        return rows, thumbnails
    listed = {entry["path"] for entry in json.loads(manifest.read_text(encoding="utf-8"))["files"]}
    for kind, sources in SOURCES.items():
        for data_path, prefix, name_key in sources:
            if data_path not in listed or not (PACK / data_path).is_file():
                continue
            data = json.loads((PACK / data_path).read_text(encoding="utf-8"))
            for record in data:
                name = str(record.get(name_key) or "").strip()
                key = str(record.get("id") or "").strip()
                if not name or not key:
                    continue
                if kind == "pose":
                    # A pose name can have several camera angles; preserve them so
                    # distinct reference selections do not compile identically.
                    prompt = "，".join(str(record.get(field) or "").strip() for field in ("姿势名称", "角度") if str(record.get(field) or "").strip())
                elif kind == "portrait":
                    prompt = "，".join(dict.fromkeys(str(record.get(field) or "").strip() for field in ("分区", "发长", "发型名称", "标题") if str(record.get(field) or "").strip()))
                else:
                    prompt = str(record.get("prompt") or record.get("关键词") or name).strip()
                identity = f"reference:{kind}:{Path(data_path).stem}:{key}"
                image = str(record.get("thumb") or record.get("缩略图") or "")
                relative = PurePosixPath(prefix) / image
                thumbnail_url = None
                # No URL, absolute path, traversal or unlisted file may enter the map.
                if image and ":" not in image and "\\" not in image and not PurePosixPath(image).is_absolute() and ".." not in relative.parts and relative.as_posix() in listed:
                    token = hashlib.sha256(identity.encode()).hexdigest()
                    thumbnails[token] = relative.as_posix()
                    thumbnail_url = f"/ai/image-studio/catalog/thumbnail/{token}"
                search_fields = [record.get(field) for field in ("检索", "分类", "一级分类", "体系", "分区", "发长", "标签", "group")]
                search_text = " ".join(" ".join(map(str, value)) if isinstance(value, list) else str(value or "") for value in search_fields).casefold()
                rows[kind].append({"id": identity, "kind": kind, "name": name, "prompt": prompt[:2000], "source": "reference", "referenceAvailable": bool(thumbnail_url), "thumbnailUrl": thumbnail_url, "_search": search_text})
    return rows, thumbnails


def all_catalog(kind: str) -> list[dict]:
    """Full candidates for internal planning; callers must bound model context."""
    return list_catalog(kind) + [{key: value for key, value in row.items() if key != "_search"} for row in _load()[0][kind]]


def planning_candidates(kind: str, terms: list[str], limit: int = 32) -> list[dict]:
    """Return bounded, deterministic candidates; validate responses against these exact rows."""
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    items = all_catalog(kind)
    needles = [term.strip().casefold() for term in terms if term.strip()]
    matches = [item for item in items if any(term in item["name"].casefold() or item["name"].casefold() in term for term in needles)]
    return (matches or items)[:limit]


def catalog_page(kind: str, query: str, offset: int, limit: int) -> dict:
    search = query.strip().casefold()
    original = [{**item, "thumbnailUrl": None} for item in list_catalog(kind, query)]
    imported = [{key: value for key, value in item.items() if key != "_search"} for item in _load()[0][kind]
                if not search or search in item["name"].casefold() or search in item["prompt"].casefold() or search in item["_search"]]
    items = original + imported
    return {"items": items[offset:offset + limit], "total": len(items), "offset": offset, "limit": limit,
            "source": "mixed", "notice": "参考素材保留原许可与署名；图库原许可注明非商业限制。handraw-style by yang0 (https://github.com/yang0/handraw-style)"}


def thumbnail_path(token: str) -> Path | None:
    relative = _load()[1].get(token)
    if not relative:
        return None
    root = PACK.resolve()
    target = (root / relative).resolve()
    if not target.is_relative_to(root) or not target.is_file() or target.suffix.lower() != ".webp":
        return None
    return target
