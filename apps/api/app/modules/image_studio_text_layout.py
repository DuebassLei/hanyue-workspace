"""Versioned, owner-scoped text overlays; originals remain unchanged."""
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from .. import models
from ..core.deps import CurrentUser, DbSession, conflict, not_found
from ..core.rbac import require_permission

router = APIRouter(dependencies=[require_permission('images.use')])


class Layer(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(max_length=120)
    position: Literal['top', 'center', 'bottom']
    color: str = Field(pattern=r'^#[0-9a-fA-F]{6}$')
    size: int = Field(ge=2, le=15, strict=True)


class LayoutUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: int = Field(ge=0, strict=True)
    layers: list[Layer] = Field(max_length=20)
    crop: Literal['original', 'square', '4:5'] | None = None


def owned_asset(db, user, asset_id):
    asset = db.get(models.Asset, asset_id)
    if not asset or asset.owner_user_id != user.id or not asset.mime_type.startswith('image/'):
        raise not_found('素材')


def stale():
    return conflict('layout_conflict', '排版已在其他位置修改，请先保存本地内容再重新加载。')


@router.get('/ai/image-studio/assets/{asset_id}/text-layout')
def get_layout(asset_id: str, db: DbSession, user: CurrentUser):
    owned_asset(db, user, asset_id)
    row = db.get(models.ImageStudioTextLayout, asset_id)
    if row is None:
        return {'revision': 0, 'layers': []}
    if row.owner_user_id != user.id:
        raise not_found('排版')
    stored = row.layers
    if isinstance(stored, dict):
        return {'revision': row.revision, 'layers': stored['layers'], 'crop': stored.get('crop', 'original')}
    return {'revision': row.revision, 'layers': stored}


@router.put('/ai/image-studio/assets/{asset_id}/text-layout')
def put_layout(asset_id: str, payload: LayoutUpdate, db: DbSession, user: CurrentUser):
    owned_asset(db, user, asset_id)
    layers = [layer.model_dump() for layer in payload.layers]
    if payload.revision == 0:
        stored = {'layers': layers, 'crop': payload.crop} if payload.crop else layers
        db.add(models.ImageStudioTextLayout(asset_id=asset_id, owner_user_id=user.id, revision=1, layers=stored))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise stale()
        return {'revision': 1, 'layers': layers}
    existing = db.get(models.ImageStudioTextLayout, asset_id)
    crop = payload.crop if payload.crop is not None else (existing.layers.get('crop') if existing and isinstance(existing.layers, dict) else None)
    stored = {'layers': layers, 'crop': crop} if crop else layers
    result = db.execute(update(models.ImageStudioTextLayout).where(
        models.ImageStudioTextLayout.asset_id == asset_id,
        models.ImageStudioTextLayout.owner_user_id == user.id,
        models.ImageStudioTextLayout.revision == payload.revision,
    ).values(layers=stored, revision=payload.revision + 1))
    if result.rowcount != 1:
        db.rollback()
        raise stale()
    db.commit()
    return {'revision': payload.revision + 1, 'layers': layers}
