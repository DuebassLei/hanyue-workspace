"""Owner-scoped persistence for user-curated topic ideas."""

from __future__ import annotations

from sqlalchemy import String, cast, func, literal, or_, select
from sqlalchemy.orm import Session

from .. import models
from ..core import pagination

STATUSES = {"new", "developing", "ready", "archived"}
MAX_TAGS = 30
MAX_TAG_LENGTH = 40


def normalize_title(value: str) -> str:
    title = value.strip()
    if not title:
        raise ValueError("标题不能为空")
    if len(title) > 200:
        raise ValueError("标题最长 200 字")
    return title


def normalize_tags(tags: list[str]) -> list[str]:
    if len(tags) > MAX_TAGS:
        raise ValueError(f"标签最多 {MAX_TAGS} 个")
    normalized = []
    seen = set()
    for tag in tags:
        value = tag.strip()
        if not value:
            raise ValueError("标签不能为空")
        if len(value) > MAX_TAG_LENGTH:
            raise ValueError(f"标签最长 {MAX_TAG_LENGTH} 字")
        if value not in seen:
            normalized.append(value)
            seen.add(value)
    return normalized


def _search_clause(dialect: str, term: str):
    """Match title, summary, or any tag. Tags are a JSON array of strings.

    SQLite stores JSON as text and json_each walks the array. PostgreSQL uses
    jsonb_array_elements_text. Both are correlated EXISTS so the predicate
    composes with the shared keyset pagination without changing sort order.
    """
    clauses = [
        models.TopicIdea.title.ilike(term),
        models.TopicIdea.summary.ilike(term),
    ]
    if dialect == "postgresql":
        tag_values = func.jsonb_array_elements_text(
            cast(models.TopicIdea.tags, String)
        ).column_valued("tag")
        tag_match = (
            select(literal(1))
            .select_from(tag_values)
            .where(tag_values.ilike(term))
            .correlate(models.TopicIdea)
            .exists()
        )
    else:
        tag_values = func.json_each(models.TopicIdea.tags).table_valued("value")
        tag_match = (
            select(literal(1))
            .select_from(tag_values)
            .where(cast(tag_values.c.value, String).ilike(term))
            .correlate(models.TopicIdea)
            .exists()
        )
    return or_(*clauses, tag_match)


def list_ideas(
    db: Session,
    *,
    owner_user_id: str,
    workspace_id: str,
    q: str | None = None,
    track: str | None = None,
    status: str | None = None,
    favorite: bool | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> tuple[list[models.TopicIdea], str | None]:
    stmt = select(models.TopicIdea).where(
        models.TopicIdea.owner_user_id == owner_user_id,
        models.TopicIdea.workspace_id == workspace_id,
    )
    if q and q.strip():
        stmt = stmt.where(_search_clause(db.get_bind().dialect.name, f"%{q.strip()}%"))
    if track and track.strip():
        stmt = stmt.where(models.TopicIdea.track == track.strip())
    if status:
        stmt = stmt.where(models.TopicIdea.status == status)
    if favorite is not None:
        stmt = stmt.where(models.TopicIdea.favorite.is_(favorite))
    return pagination.paginate(
        db,
        stmt,
        models.TopicIdea,
        sort_column=models.TopicIdea.updated_at,
        cursor=cursor,
        limit=limit,
        descending=True,
    )


def get_idea(db: Session, *, owner_user_id: str, workspace_id: str, idea_id: str):
    return db.scalar(
        select(models.TopicIdea).where(
            models.TopicIdea.id == idea_id,
            models.TopicIdea.owner_user_id == owner_user_id,
            models.TopicIdea.workspace_id == workspace_id,
        )
    )


def create_idea(db: Session, *, owner_user_id: str, workspace_id: str, values: dict):
    row = models.TopicIdea(
        owner_user_id=owner_user_id,
        workspace_id=workspace_id,
        title=normalize_title(values["title"]),
        summary=values.get("summary", "").strip(),
        track=values.get("track", "").strip(),
        tags=normalize_tags(values.get("tags", [])),
        status=values.get("status", "new"),
        favorite=values.get("favorite", False),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def update_idea(db: Session, row: models.TopicIdea, values: dict):
    if "title" in values:
        row.title = normalize_title(values["title"])
    if "summary" in values:
        row.summary = values["summary"].strip()
    if "track" in values:
        row.track = values["track"].strip()
    if "tags" in values:
        row.tags = normalize_tags(values["tags"])
    for key in ("status", "favorite"):
        if key in values:
            setattr(row, key, values[key])
    db.commit()
    db.refresh(row)
    return row
