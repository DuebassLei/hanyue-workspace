def test_existing_sqlite_draft_table_token_migration(tmp_path, monkeypatch):
    import json
    from sqlalchemy import create_engine, text
    from app.core import db

    engine = create_engine(f'sqlite:///{(tmp_path / "old.db").as_posix()}')
    with engine.begin() as conn:
        conn.execute(text('CREATE TABLE image_studio_drafts (project_id VARCHAR(32) PRIMARY KEY, base_revision INTEGER NOT NULL, revision INTEGER NOT NULL, content JSON NOT NULL)'))
        conn.execute(text('INSERT INTO image_studio_drafts VALUES (:id, 1, 1, :content)'), {'id': 'p', 'content': json.dumps({'title': 'old'})})
    monkeypatch.setattr(db, 'engine', engine)
    db._apply_additive_migrations()
    with engine.connect() as conn:
        row = conn.execute(text('SELECT token, content FROM image_studio_drafts WHERE project_id=:id'), {'id': 'p'}).one()
        assert row.token == ''
        assert json.loads(row.content)['title'] == 'old'
    engine.dispose()


def test_concurrent_draft_writers_and_legacy_commit(client):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    token = client.post('/api/v1/auth/login', json={'subject': 'draft-race', 'displayName': 'draft-race'}).json()['token']
    headers = {'Authorization': f'Bearer {token}'}
    def project_url():
        project = client.post('/api/v1/ai/image-studio/projects', headers=headers, json={'title': '原稿'}).json()
        return '/api/v1/ai/image-studio/projects/' + project['id']
    url = project_url()
    barrier = Barrier(2)
    def write_draft(name):
        barrier.wait()
        return client.put(url + '/draft', headers=headers, json={'baseRevision': 1, 'draftRevision': 0, 'title': name, 'pages': [], 'sharedSelections': {}}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write_draft, ['甲', '乙']))
    assert sorted(results) == [200, 409]

    url = project_url()
    draft = {'baseRevision': 1, 'draftRevision': 0, 'title': '草稿', 'pages': [], 'sharedSelections': {}}
    initial = client.put(url + '/draft', headers=headers, json=draft)
    assert initial.status_code == 200
    token = initial.json()['draftToken']
    barrier = Barrier(2)
    def commit(legacy):
        payload = {'revision': 1, 'title': '旧版' if legacy else '草稿提交', 'pages': []}
        if not legacy:
            payload['draftRevision'] = 1
            payload['draftToken'] = token
        barrier.wait()
        return client.put(url, headers=headers, json=payload).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(commit, [True, False]))
    assert sorted(results) == [200, 409]
    latest = client.get(url + '/draft', headers=headers).json()
    assert latest.get('draft') is None or latest['stale'] is True


def test_get_draft_handles_deleted_legacy_row_during_token_assignment(client, monkeypatch):
    from sqlalchemy import delete, update
    from sqlalchemy.orm import Session
    from app import models

    auth = client.post('/api/v1/auth/login', json={'subject': 'draft-get-race', 'displayName': 'draft-get-race'}).json()['token']
    headers = {'Authorization': f'Bearer {auth}'}
    project = client.post('/api/v1/ai/image-studio/projects', headers=headers, json={'title': '图'}).json()
    url = '/api/v1/ai/image-studio/projects/' + project['id']
    payload = {'baseRevision': 1, 'draftRevision': 0, 'title': 'A', 'pages': [], 'sharedSelections': {}}
    assert client.put(url + '/draft', headers=headers, json=payload).status_code == 200
    from app.core.db import SessionLocal
    with SessionLocal() as db:
        db.execute(update(models.ImageStudioDraft).where(models.ImageStudioDraft.project_id == project['id']).values(token=''))
        db.commit()
    original = Session.execute
    deleted = False
    def race(session, statement, *args, **kwargs):
        nonlocal deleted
        if not deleted and getattr(statement, 'is_update', False) and getattr(statement.table, 'name', '') == 'image_studio_drafts':
            deleted = True
            with SessionLocal() as other:
                other.execute(delete(models.ImageStudioDraft).where(models.ImageStudioDraft.project_id == project['id']))
                other.commit()
        return original(session, statement, *args, **kwargs)
    monkeypatch.setattr(Session, 'execute', race)
    response = client.get(url + '/draft', headers=headers)
    assert deleted and response.status_code == 200, response.text
    assert response.json()['draft'] is None


def test_draft_instance_token_prevents_aba_for_all_writes(client):
    auth = client.post('/api/v1/auth/login', json={'subject': 'draft-aba', 'displayName': 'draft-aba'}).json()['token']
    headers = {'Authorization': f'Bearer {auth}'}
    project = client.post('/api/v1/ai/image-studio/projects', headers=headers, json={'title': '图'}).json()
    url = '/api/v1/ai/image-studio/projects/' + project['id']
    payload = {'baseRevision': 1, 'draftRevision': 0, 'title': 'A', 'pages': [], 'sharedSelections': {}}
    first = client.put(url + '/draft', headers=headers, json=payload).json()
    from app.core.db import SessionLocal
    from app import models
    with SessionLocal() as db:
        legacy = db.get(models.ImageStudioDraft, project['id'])
        legacy.token = ''
        db.commit()
    first = client.get(url + '/draft', headers=headers).json()
    assert first['draftToken'] and first['title'] == 'A'
    assert client.get(url + '/draft', headers=headers).json()['draftToken'] == first['draftToken']
    assert client.post(url + '/draft/discard', headers=headers, json={'baseRevision': 1, 'draftRevision': 1, 'draftToken': first['draftToken']}).status_code == 200
    second = client.put(url + '/draft', headers=headers, json={**payload, 'title': 'B'}).json()
    assert second['draftRevision'] == first['draftRevision'] == 1
    assert second['draftToken'] != first['draftToken']
    assert client.post(url + '/draft/discard', headers=headers, json={'baseRevision': 1, 'draftRevision': 1, 'draftToken': first['draftToken']}).status_code == 409
    assert client.put(url + '/draft', headers=headers, json={**payload, 'draftRevision': 1, 'draftToken': first['draftToken']}).status_code == 409
    assert client.put(url, headers=headers, json={'revision': 1, 'title': 'A', 'pages': [], 'draftRevision': 1, 'draftToken': first['draftToken']}).status_code == 409
    assert client.get(url + '/draft', headers=headers).json()['title'] == 'B'


def test_draft_revision_and_legacy_commit_conflict(client):
    token = client.post('/api/v1/auth/login', json={'subject': 'draft-cas', 'displayName': 'draft-cas'}).json()['token']
    headers = {'Authorization': f'Bearer {token}'}
    project = client.post('/api/v1/ai/image-studio/projects', headers=headers, json={'title': '原稿'}).json()
    url = '/api/v1/ai/image-studio/projects/' + project['id']
    draft = {'baseRevision': 1, 'draftRevision': 0, 'title': '草稿', 'pages': [{'subject': '猫'}], 'sharedSelections': {}}
    response = client.put(url + '/draft', headers=headers, json=draft)
    assert response.status_code == 200, response.text
    assert response.json()['draftRevision'] == 1
    assert client.put(url + '/draft', headers=headers, json=draft).status_code == 409
    assert client.get(url, headers=headers).json()['revision'] == 1
    assert client.get(url + '/draft', headers=headers).json()['title'] == '草稿'
    assert client.put(url, headers=headers, json={'title': '旧客户端', 'revision': 1, 'pages': []}).status_code == 200
    assert client.put(url + '/draft', headers=headers, json={**draft, 'draftRevision': 1}).status_code == 409
    stale = client.get(url + '/draft', headers=headers).json()
    assert stale['stale'] is True and stale['title'] == '草稿'
    assert client.put(url, headers=headers, json={'title': '覆盖', 'revision': 2, 'draftRevision': 1, 'pages': []}).status_code == 409
    assert client.post(url + '/draft/discard', headers=headers, json={'baseRevision': 2, 'draftRevision': 2, 'draftToken': response.json()['draftToken']}).status_code == 409
    assert client.get(url + '/draft', headers=headers).json()['title'] == '草稿'
    assert client.post(url + '/draft/discard', headers=headers, json={'baseRevision': 2, 'draftRevision': 1, 'draftToken': response.json()['draftToken']}).status_code == 200
    assert client.get(url + '/draft', headers=headers).json()['draft'] is None


def test_draft_commit_consumes_expected_version(client):
    token = client.post('/api/v1/auth/login', json={'subject': 'draft-commit', 'displayName': 'draft-commit'}).json()['token']
    headers = {'Authorization': f'Bearer {token}'}
    project = client.post('/api/v1/ai/image-studio/projects', headers=headers, json={'title': '原稿'}).json()
    url = '/api/v1/ai/image-studio/projects/' + project['id']
    draft = {'baseRevision': 1, 'draftRevision': 0, 'title': '草稿', 'pages': [{'subject': '猫'}], 'sharedSelections': {}}
    saved = client.put(url + '/draft', headers=headers, json=draft).json()
    assert client.put(url, headers=headers, json={'title': '草稿', 'revision': 1, 'draftRevision': 0, 'pages': saved['pages']}).status_code == 409
    committed = client.put(url, headers=headers, json={'title': '草稿', 'revision': 1, 'draftRevision': 1, 'draftToken': saved['draftToken'], 'pages': saved['pages']})
    assert committed.status_code == 200, committed.text
    assert committed.json()['revision'] == 2
    assert client.get(url + '/draft', headers=headers).json()['draft'] is None
