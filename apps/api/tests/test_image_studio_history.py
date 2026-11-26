from datetime import datetime, timezone

from .conftest import login


def test_history_filters_owner_paginates_and_resolves_old_assets(client):
    from app import models
    from app.core.db import SessionLocal
    from sqlalchemy import select

    owner = login(client, 'history-owner')
    other = login(client, 'history-other')
    with SessionLocal() as db:
        owner_id = db.scalar(select(models.User.id).where(models.User.auth_subject == 'history-owner'))
        other_id = db.scalar(select(models.User.id).where(models.User.auth_subject == 'history-other'))
        workspace = db.scalar(select(models.Workspace).where(models.Workspace.owner_user_id == owner_id))
        if workspace is None:
            workspace = models.Workspace(owner_user_id=owner_id, name='history')
            db.add(workspace); db.flush()
        stamp = datetime(2024, 1, 1, tzinfo=timezone.utc)
        db.add(models.Asset(id='history-asset', owner_user_id=owner_id, workspace_id=workspace.id,
                            storage_key='test', original_name='old.png', prompt='mutable asset prompt', created_at=stamp))
        db.add_all([
            models.BackgroundJob(id='history-b', owner_user_id=owner_id, queue='ai-image', kind='image-generation',
                                 payload={'prompt': 'original snapshot'}, result={'assetIds': ['history-asset', 'missing']}, status='succeeded', created_at=stamp),
            models.BackgroundJob(id='history-a', owner_user_id=owner_id, queue='ai-image', kind='image-generation',
                                 payload={}, result={}, status='failed', error_code='failed', created_at=stamp),
            models.BackgroundJob(id='history-foreign', owner_user_id=other_id, queue='ai-image', kind='image-generation', payload={'prompt':'secret'}, result={}, created_at=stamp),
            models.BackgroundJob(id='history-unrelated', owner_user_id=owner_id, queue='ai-text', kind='other', payload={}, result={}, created_at=stamp),
            models.ImageJob(id='history-processing', owner_user_id=owner_id, asset_id='history-asset', operation='resize', status='succeeded', output_asset_ids=['history-asset'], created_at=stamp),
        ])
        db.commit()
    url = '/api/v1/ai/image-studio/history'
    first = client.get(url, headers=owner, params={'limit': 1}).json()
    assert [x['id'] for x in first['items']] == ['history-b']
    item = first['items'][0]
    assert item['prompt'] == 'original snapshot'
    assert item['results'][0]['asset']['id'] == 'history-asset'
    assert item['results'][1]['asset'] is None
    with SessionLocal() as db:
        db.get(models.Asset, 'history-asset').prompt = 'updated asset prompt'
        db.commit()
    refreshed = client.get(url, headers=owner, params={'limit': 1}).json()['items'][0]
    assert refreshed['prompt'] == 'original snapshot'
    assert refreshed['results'][0]['asset']['prompt'] == 'updated asset prompt'
    second = client.get(url, headers=owner, params={'limit': 1, 'cursor': first['nextCursor']}).json()
    assert [x['id'] for x in second['items']] == ['history-a']
    assert second['items'][0]['prompt'] is None
    assert second['nextCursor'] is None
    processing = client.get(url, headers=owner, params={'category': 'processing'}).json()
    assert [x['id'] for x in processing['items']] == ['history-processing']
    assert processing['items'][0]['results'][0]['asset']['id'] == 'history-asset'
    assert client.get(url, headers=other).json()['items'][0]['id'] == 'history-foreign'
    assert client.get(url, headers=owner, params={'cursor': 'invalid'}).status_code == 400
    assert client.get(url, headers=owner, params={'limit': 0}).status_code == 422


def test_history_requires_images_permission(client):
    headers = login(client, 'history-unprivileged', role='member')
    assert client.get('/api/v1/ai/image-studio/history', headers=headers).status_code == 403
