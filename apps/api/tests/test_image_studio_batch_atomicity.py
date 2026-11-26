def test_batch_rolls_back_first_job_when_second_page_is_invalid(client, monkeypatch):
    from sqlalchemy import select
    from app import models
    from app.core import queue
    from app.core.db import SessionLocal
    from app.services import image_provider

    dispatched = []
    monkeypatch.setattr(queue, 'dispatch', lambda job_id, **kw: dispatched.append(job_id))
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda *args: {
        'modelId': 'model-a', 'supportedImageSizes': {'3:4': '768x1024'},
    })
    token = client.post('/api/v1/auth/login', json={'subject': 'batch-rollback', 'displayName': 'batch-rollback'}).json()['token']
    headers = {'Authorization': f'Bearer {token}'}
    project = client.post('/api/v1/ai/image-studio/projects', headers=headers, json={'title': '事务测试'}).json()
    url = '/api/v1/ai/image-studio/projects/' + project['id']
    saved = client.put(url, headers=headers, json={'title': '事务测试', 'revision': project['revision'], 'pages': [{'subject': '猫'}, {'subject': ''}]}).json()
    result = client.post(url + '/batches', headers=headers, json={
        'revision': saved['revision'], 'idempotencyKey': 'atomic-test', 'pageIds': [page['id'] for page in saved['pages']],
    })
    assert result.status_code == 422, result.text
    with SessionLocal() as db:
        assert not db.scalars(select(models.ImageStudioBatch).where(models.ImageStudioBatch.project_id == project['id'])).all()
        assert not db.scalars(select(models.BackgroundJob).where(models.BackgroundJob.payload['studioSnapshot']['projectId'].as_string() == project['id'])).all()
    assert dispatched == []
