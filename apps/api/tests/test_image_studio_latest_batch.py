from datetime import datetime, timedelta, timezone


def test_latest_batch_scoped_to_project_and_owner(client):
    from app import models
    from app.core.db import SessionLocal

    def login(subject):
        token = client.post('/api/v1/auth/login', json={'subject': subject}).json()['token']
        return {'Authorization': f'Bearer {token}'}

    owner = login('latest-batch-owner')
    other = login('latest-batch-other')
    base = '/api/v1/ai/image-studio/projects'
    project = client.post(base, headers=owner, json={'title': '项目'}).json()
    project = client.put(f"{base}/{project['id']}", headers=owner, json={'title': '项目', 'revision': project['revision'], 'pages': [{'subject': '猫'}]}).json()
    second = client.post(base, headers=owner, json={'title': '另一项目'}).json()
    url = f"{base}/{project['id']}/latest-batch"
    assert client.get(url, headers=owner).json() == {'batchId': None, 'jobs': []}
    assert client.get(url, headers=other).status_code == 404
    assert client.get(url).status_code == 401

    with SessionLocal() as db:
        owner_id = db.get(models.ImageStudioProject, project['id']).owner_user_id
        older = models.ImageStudioBatch(id='a' * 32, owner_user_id=owner_id, project_id=project['id'], idempotency_key='latest-a', fingerprint='a', jobs=[], created_at=datetime.now(timezone.utc) - timedelta(seconds=1))
        latest = models.ImageStudioBatch(id='b' * 32, owner_user_id=owner_id, project_id=project['id'], idempotency_key='latest-b', fingerprint='b', jobs=[], created_at=datetime.now(timezone.utc))
        unrelated = models.ImageStudioBatch(id='c' * 32, owner_user_id=owner_id, project_id=second['id'], idempotency_key='latest-c', fingerprint='c', jobs=[], created_at=datetime.now(timezone.utc) + timedelta(seconds=1))
        job = models.BackgroundJob(id='d' * 32, owner_user_id=owner_id, queue='ai-image', kind='image-generation', status='queued', payload={'studioSnapshot': {'projectId': project['id'], 'projectRevision': project['revision'], 'batchId': latest.id, 'pageId': project['pages'][0]['id']}})
        latest.jobs = [{'pageId': project['pages'][0]['id'], 'jobId': job.id}]
        db.add_all([older, latest, unrelated, job]); db.commit()
    result = client.get(url, headers=owner).json()
    assert result['batchId'] == 'b' * 32
    assert result['jobs'][0]['jobId'] == 'd' * 32
    assert result['jobs'][0]['status'] == 'queued'
    with SessionLocal() as db:
        job = db.get(models.BackgroundJob, 'd' * 32)
        job.status = 'succeeded'; db.commit()
    assert client.get(url, headers=owner).json()['jobs'][0]['status'] == 'succeeded'
    with SessionLocal() as db:
        job = db.get(models.BackgroundJob, 'd' * 32)
        other_user = db.query(models.User).filter_by(auth_subject='latest-batch-other').one()
        job.owner_user_id = other_user.id; db.commit()
    assert client.get(url, headers=owner).json() == {'batchId': None, 'jobs': []}
    with SessionLocal() as db:
        db.delete(db.get(models.BackgroundJob, 'd' * 32)); db.commit()
    assert client.get(url, headers=owner).json() == {'batchId': None, 'jobs': []}
    assert client.get(url, headers=other).status_code == 404
    saved = client.put(f"{base}/{project['id']}", headers=owner, json={'title': '更新', 'revision': project['revision'], 'pages': project['pages']})
    assert saved.status_code == 200
    assert client.get(url, headers=owner).json() == {'batchId': None, 'jobs': []}
