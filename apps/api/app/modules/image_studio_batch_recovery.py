"""Recover the latest batch of the currently committed project revision."""
from fastapi import APIRouter
from sqlalchemy import select

from .. import models
from ..core.deps import CurrentUser, DbSession, not_found
from ..core.rbac import require_permission
from .ai_images import get_studio_batch

router = APIRouter(dependencies=[require_permission('images.use')])


@router.get('/ai/image-studio/projects/{project_id}/latest-batch')
def latest_batch(project_id: str, user: CurrentUser, db: DbSession):
    project = db.scalar(select(models.ImageStudioProject).where(
        models.ImageStudioProject.id == project_id,
        models.ImageStudioProject.owner_user_id == user.id,
    ).with_for_update())
    if not project:
        raise not_found('生图项目')
    batch = db.scalar(select(models.ImageStudioBatch).where(
        models.ImageStudioBatch.project_id == project_id,
        models.ImageStudioBatch.owner_user_id == user.id,
    ).order_by(models.ImageStudioBatch.created_at.desc(), models.ImageStudioBatch.id.desc()).limit(1))
    empty = {'batchId': None, 'jobs': []}
    if not batch or not batch.jobs:
        return empty
    # A batch belongs to its frozen project revision; never show an old batch as
    # the current project's work, nor trust missing or mismatched job records.
    pages = {page.get('id') for page in project.pages or [] if isinstance(page, dict)}
    for item in batch.jobs:
        if not isinstance(item, dict) or item.get('pageId') not in pages or not item.get('jobId'):
            return empty
        job = db.get(models.BackgroundJob, item['jobId'])
        snapshot = (job.payload or {}).get('studioSnapshot', {}) if job and isinstance(job.payload, dict) else {}
        if not job or job.owner_user_id != user.id or snapshot.get('projectId') != project_id or snapshot.get('projectRevision') != project.revision or snapshot.get('batchId') != batch.id or snapshot.get('pageId') != item['pageId']:
            return empty
    return get_studio_batch(project_id, batch.id, user, db)
