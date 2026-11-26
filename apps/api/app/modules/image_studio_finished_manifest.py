"""Point-in-time export metadata; the underlying asset files are not locked."""
from fastapi import APIRouter, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from pydantic import ValidationError

from .image_studio_text_layout import Layer

from .. import models
from ..core.deps import ApiError, CurrentUser, DbSession, conflict, not_found
from ..core.rbac import require_permission

router = APIRouter(dependencies=[require_permission('images.use')])


def read_manifest(db: Session, project_id: str, owner_id: str, revision: int) -> dict:
    project = db.scalar(select(models.ImageStudioProject).where(
        models.ImageStudioProject.id == project_id, models.ImageStudioProject.owner_user_id == owner_id,
    ))
    if not project:
        raise not_found('生图项目')
    if project.revision != revision:
        raise conflict('revision_conflict', '项目已更新，请重新加载。')
    raw_pages = project.pages
    if not isinstance(raw_pages, list) or len(raw_pages) > 30 or any(not isinstance(p, dict) or not isinstance(p.get('id'), str) or not 0 < len(p['id']) <= 32 for p in raw_pages) or len({p['id'] for p in raw_pages}) != len(raw_pages):
        raise ApiError('invalid_manifest', '项目页面数据无效', status_code=409)
    pages = []
    total_assets = 0
    snapshot = models.BackgroundJob.payload['studioSnapshot']
    for page in raw_pages:
        page_id = page['id']
        job = db.scalar(select(models.BackgroundJob).where(
            models.BackgroundJob.owner_user_id == owner_id,
            models.BackgroundJob.kind == 'image-generation',
            snapshot['projectId'].as_string() == project_id,
            snapshot['pageId'].as_string() == page_id,
            snapshot['projectRevision'].as_integer() == revision,
        ).order_by(models.BackgroundJob.created_at.desc(), models.BackgroundJob.id.desc()).limit(1))
        entries = []
        if job and job.status == 'succeeded':
            result = job.result
            ids = result.get('assetIds') if isinstance(result, dict) else None
            if not isinstance(ids, list) or not ids or len(ids) > 30 or any(not isinstance(a, str) or not 0 < len(a) <= 32 for a in ids) or len(set(ids)) != len(ids):
                raise ApiError('invalid_results', '任务结果无效', status_code=409)
            total_assets += len(ids)
            if total_assets > 30:
                raise ApiError('invalid_results', '成品数量超过 30 张', status_code=409)
            for asset_id in ids:
                asset = db.get(models.Asset, asset_id)
                if not asset or asset.owner_user_id != owner_id or asset.mime_type not in ('image/png', 'image/jpeg', 'image/webp', 'image/gif'):
                    raise ApiError('asset_missing', '结果素材不可用', status_code=409)
                layout = db.get(models.ImageStudioTextLayout, asset_id)
                if layout and layout.owner_user_id != owner_id:
                    raise not_found('排版')
                stored = layout.layers if layout else []
                crop = stored.get('crop', 'original') if isinstance(stored, dict) else 'original'
                layers = stored.get('layers') if isinstance(stored, dict) else stored
                if crop not in ('original', 'square', '4:5') or not isinstance(layers, list) or len(layers) > 20 or (layout and (not isinstance(layout.revision, int) or layout.revision < 1)):
                    raise ApiError('invalid_layout', '排版数据无效', status_code=409)
                try:
                    validated = [Layer.model_validate(layer).model_dump() for layer in layers]
                except ValidationError as exc:
                    raise ApiError('invalid_layout', '排版数据无效', status_code=409) from exc
                entries.append({'assetId': asset_id, 'layoutRevision': layout.revision if layout else 0,
                                'layout': {'crop': crop, 'layers': validated}})
        pages.append({'pageId': page_id, 'jobId': job.id if job else None, 'status': job.status if job else 'missing', 'assets': entries})
    return {'revision': revision, 'pages': pages}


@router.get('/ai/image-studio/projects/{project_id}/finished-manifest')
def finished_manifest(project_id: str, user: CurrentUser, db: DbSession, revision: int = Query(ge=1)):
    # Authentication may already have started a transaction on db; use an independent
    # connection and explicitly BEGIN before the first SELECT (sqlite legacy driver).
    owner_id = user.id
    engine = db.get_bind()
    # Authentication and RBAC are read-only here. Release their checked-out connection
    # before opening the independent snapshot to avoid pool starvation under load.
    db.rollback()
    with engine.connect() as conn:
        # 两种方言都要同一时刻的只读快照：SQLite 用显式 BEGIN 固定快照，
        # PostgreSQL 用 REPEATABLE READ 只读事务，避免清单里的页、任务和排版来自不同时刻。
        if engine.dialect.name == 'postgresql':
            conn.exec_driver_sql('BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY')
        else:
            conn.exec_driver_sql('BEGIN')
        try:
            with Session(bind=conn, autoflush=False) as snapshot_db:
                return read_manifest(snapshot_db, project_id, owner_id, revision)
        finally:
            conn.rollback()
