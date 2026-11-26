from sqlalchemy import select
from .conftest import login


def test_text_layout_owner_revision_validation_and_restore(client):
    from app import models
    from app.core.db import SessionLocal
    owner = login(client, 'layout-owner')
    other = login(client, 'layout-other')
    member = login(client, 'layout-member', role='member')
    with SessionLocal() as db:
        user = db.scalar(select(models.User).where(models.User.auth_subject == 'layout-owner'))
        workspace = db.scalar(select(models.Workspace).where(models.Workspace.owner_user_id == user.id))
        if workspace is None:
            workspace = models.Workspace(owner_user_id=user.id, name='layout')
            db.add(workspace); db.flush()
        db.add(models.Asset(id='layout-asset', owner_user_id=user.id, workspace_id=workspace.id, storage_key='test', mime_type='image/png'))
        db.commit()
    url = '/api/v1/ai/image-studio/assets/layout-asset/text-layout'
    assert client.get(url, headers=other).status_code == 404
    assert client.get(url, headers=member).status_code == 403
    assert client.get(url, headers=owner).json() == {'revision': 0, 'layers': []}
    layer = {'text': '标题', 'position': 'top', 'color': '#ffffff', 'size': 5}
    assert client.put(url, headers=owner, json={'revision': 0, 'layers': [layer]}).json()['revision'] == 1
    assert client.put(url, headers=owner, json={'revision': 0, 'layers': []}).status_code == 409
    assert client.get(url, headers=owner).json() == {'revision': 1, 'layers': [layer]}
    assert client.put(url, headers=owner, json={'revision': 1, 'layers': [dict(layer, size=99)]}).status_code == 422
    assert client.put(url, headers=other, json={'revision': 1, 'layers': []}).status_code == 404
    updated = client.put(url, headers=owner, json={'revision': 1, 'layers': [], 'crop': '4:5'})
    assert updated.json()['revision'] == 2
    assert client.get(url, headers=owner).json()['crop'] == '4:5'
    assert client.put(url, headers=owner, json={'revision': 2, 'layers': [], 'crop': 'bad'}).status_code == 422
    assert client.put(url, headers=owner, json={'revision': 2, 'layers': [layer]}).status_code == 200
    assert client.get(url, headers=owner).json()['crop'] == '4:5'
