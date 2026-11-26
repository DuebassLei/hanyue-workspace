"""Deterministic compilation of image studio scene and selection snapshots."""

_SELECTIONS = (
    ("pose", "姿势"),
    ("clothes", "服装"),
    ("portrait", "人像"),
    ("style", "画风"),
    ("sceneStyle", "场景画风"),
    ("color", "主题色"),
    ("layout", "版式"),
)


def compile_prompt(request: dict, *, handdraw_style: str = "", builtin_reference: bool = False) -> dict:
    """Compile structured scene content without mutating the input snapshot."""
    subject = request.get("subject")
    if not isinstance(subject, str) or not subject.strip():
        raise ValueError("画面内容不能为空")
    # Client handdrawPrompt is a legacy snapshot, never an authoritative instruction.
    parts = [f"画面内容：{subject.strip()}。"]
    if handdraw_style:
        parts.append(f"手绘风格：{handdraw_style}")
    selections = request.get("selections") or {}
    overrides = request.get("pageSelections") or {}
    for kind, label in _SELECTIONS:
        choice = overrides.get(kind, selections.get(kind)) or {}
        text = (choice.get("prompt") or "").strip()
        if text:
            parts.append(f"{label}：{text}。")
    roles = {"pose": "姿势", "clothes": "服装", "portrait": "人像", "style": "画风",
             "sceneStyle": "场景画风", "anchor": "主体一致性", "other": "辅助参考"}
    for index, reference in enumerate(request.get("references") or [], start=2 if builtin_reference else 1):
        parts.append(f"第{index}张参考图：{roles[reference['role']]}。")
    return {"prompt": "\n".join(parts)}
