"""CRUD API for user-owned long-term topic ideas."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr, field_validator

from ..core import pagination
from ..core.deps import ApiError, CurrentUser, DbSession, default_workspace, not_found
from ..services import topic_ideas

router = APIRouter(tags=["topic-ideas"])


class TopicIdeaCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: StrictStr = Field(min_length=1, max_length=200)
    summary: StrictStr = Field(default="", max_length=10000)
    track: StrictStr = Field(default="", max_length=64)
    tags: list[StrictStr] = Field(default_factory=list, max_length=topic_ideas.MAX_TAGS)
    status: Literal["new", "developing", "ready", "archived"] = "new"
    favorite: StrictBool = False

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("标题不能为空")
        return value


class TopicIdeaPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: StrictStr | None = Field(default=None, min_length=1, max_length=200)
    summary: StrictStr | None = Field(default=None, max_length=10000)
    track: StrictStr | None = Field(default=None, max_length=64)
    tags: list[StrictStr] | None = Field(default=None, max_length=topic_ideas.MAX_TAGS)
    status: Literal["new", "developing", "ready", "archived"] | None = None
    favorite: StrictBool | None = None

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("标题不能为空")
        return value


def _out(row) -> dict:
    return {
        "id": row.id,
        "workspaceId": row.workspace_id,
        "title": row.title,
        "summary": row.summary,
        "track": row.track,
        "tags": row.tags or [],
        "status": row.status,
        "favorite": row.favorite,
        "createdAt": row.created_at,
        "updatedAt": row.updated_at,
    }


def _workspace_id(db, user) -> str:
    return default_workspace(db, user).id


def _require(db, user, idea_id):
    row = topic_ideas.get_idea(
        db,
        owner_user_id=user.id,
        workspace_id=_workspace_id(db, user),
        idea_id=idea_id,
    )
    if row is None:
        raise not_found("选题")
    return row


def _service_error(exc: ValueError) -> ApiError:
    return ApiError("invalid_topic_idea", str(exc), status_code=422)


@router.get("/topic-ideas")
def list_topic_ideas(
    user: CurrentUser,
    db: DbSession,
    response: Response,
    q: str | None = Query(default=None, max_length=200),
    track: str | None = Query(default=None, max_length=64),
    status: str | None = Query(default=None),
    favorite: bool | None = Query(default=None),
    cursor: str | None = Query(default=None, max_length=512),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    if status is not None and status not in topic_ideas.STATUSES:
        raise ApiError("invalid_topic_idea_status", "无效的选题状态", status_code=422)
    rows, next_cursor = topic_ideas.list_ideas(
        db,
        owner_user_id=user.id,
        workspace_id=_workspace_id(db, user),
        q=q,
        track=track,
        status=status,
        favorite=favorite,
        cursor=cursor,
        limit=limit,
    )
    pagination.set_cursor_header(response, next_cursor)
    return {"items": [_out(row) for row in rows]}


@router.post("/topic-ideas", status_code=201)
def create_topic_idea(payload: TopicIdeaCreate, user: CurrentUser, db: DbSession) -> dict:
    try:
        row = topic_ideas.create_idea(
            db,
            owner_user_id=user.id,
            workspace_id=_workspace_id(db, user),
            values=payload.model_dump(),
        )
    except ValueError as exc:
        raise _service_error(exc) from exc
    return _out(row)


@router.get("/topic-ideas/{idea_id}")
def get_topic_idea(idea_id: str, user: CurrentUser, db: DbSession) -> dict:
    return _out(_require(db, user, idea_id))


@router.patch("/topic-ideas/{idea_id}")
def patch_topic_idea(
    idea_id: str, payload: TopicIdeaPatch, user: CurrentUser, db: DbSession
) -> dict:
    row = _require(db, user, idea_id)
    values = payload.model_dump(exclude_unset=True)
    if any(value is None for value in values.values()):
        raise ApiError("invalid_topic_idea", "选题字段不能为 null", status_code=422)
    try:
        updated = topic_ideas.update_idea(db, row, values)
    except ValueError as exc:
        raise _service_error(exc) from exc
    return _out(updated)


@router.delete("/topic-ideas/{idea_id}", status_code=204)
def delete_topic_idea(idea_id: str, user: CurrentUser, db: DbSession) -> Response:
    row = _require(db, user, idea_id)
    db.delete(row)
    db.commit()
    return Response(status_code=204)
