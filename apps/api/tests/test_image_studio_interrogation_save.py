import io

from PIL import Image


def _login(client, subject):
    response = client.post('/api/v1/auth/login', json={'subject': subject, 'displayName': subject})
    return {'Authorization': f"Bearer {response.json()['token']}"}


def test_interrogation_save_is_conditional_private_and_provider_free(client, monkeypatch):
    from app.services import image_provider
    def forbidden(*args, **kwargs):
        raise AssertionError('save must not call a provider')
    monkeypatch.setattr(image_provider, 'interrogate_image', forbidden)
    owner, other = _login(client, 'interrogation-save-owner'), _login(client, 'interrogation-save-other')
    image = io.BytesIO()
    Image.new('RGB', (3, 4)).save(image, format='PNG')
    upload = client.post('/api/v1/assets', headers=owner, files={'file': ('test.png', image.getvalue(), 'image/png')})
    assert upload.status_code == 201, upload.text
    asset = upload.json()
    endpoint = f"/api/v1/ai/image-studio/assets/{asset['id']}/interrogation"
    assert client.put(endpoint, headers=other, json={'prompt': 'x', 'expectedPrompt': None}).status_code == 404
    assert client.put(endpoint, headers=owner, json={'prompt': ' ', 'expectedPrompt': None}).status_code == 422
    first = client.put(endpoint, headers=owner, json={'prompt': '描述一', 'expectedPrompt': None})
    assert first.status_code == 200, first.text
    stale = client.put(endpoint, headers=owner, json={'prompt': '不应覆盖', 'expectedPrompt': None})
    assert stale.status_code == 409, stale.text
    assert next(a for a in client.get('/api/v1/assets', headers=owner).json() if a['id'] == asset['id'])['prompt'] == '描述一'
    second = client.put(endpoint, headers=owner, json={'prompt': '描述二', 'expectedPrompt': '描述一'})
    assert second.status_code == 200, second.text
    assert next(a for a in client.get('/api/v1/assets', headers=owner).json() if a['id'] == asset['id'])['prompt'] == '描述二'


def test_interrogation_returns_pre_call_asset_prompt(client, monkeypatch):
    from app.services import image_provider
    from app import models
    owner = _login(client, 'interrogation-snapshot-owner')
    image = io.BytesIO()
    Image.new('RGB', (3, 4)).save(image, format='PNG')
    asset = client.post('/api/v1/assets', headers=owner, files={'file': ('test.png', image.getvalue(), 'image/png')}).json()
    endpoint = f"/api/v1/ai/image-studio/assets/{asset['id']}/interrogation"
    assert client.put(endpoint, headers=owner, json={'prompt': '原值', 'expectedPrompt': None}).status_code == 200
    def fake_provider(db, *args, **kwargs):
        db.get(models.Asset, asset['id']).prompt = '模型调用期间修改'
        db.commit()
        return '反推结果'
    monkeypatch.setattr(image_provider, 'interrogate_image', fake_provider)
    response = client.post('/api/v1/ai/image-interrogate', headers=owner, json={'assetId': asset['id'], 'saveToAsset': False})
    assert response.status_code == 200, response.text
    assert response.json()['assetPrompt'] == '原值'
    assert client.put(endpoint, headers=owner, json={'prompt': '反推结果', 'expectedPrompt': response.json()['assetPrompt']}).status_code == 409


def test_legacy_interrogation_save_preserves_concurrent_change_and_result(client, monkeypatch):
    from app.services import image_provider
    from app import models
    owner = _login(client, 'legacy-interrogation-conflict')
    image = io.BytesIO()
    Image.new('RGB', (3, 4)).save(image, format='PNG')
    asset = client.post('/api/v1/assets', headers=owner, files={'file': ('test.png', image.getvalue(), 'image/png')}).json()
    def fake_provider(db, *args, **kwargs):
        db.get(models.Asset, asset['id']).prompt = '并发新值'
        db.commit()
        return '反推结果'
    monkeypatch.setattr(image_provider, 'interrogate_image', fake_provider)
    response = client.post('/api/v1/ai/image-interrogate', headers=owner, json={'assetId': asset['id'], 'saveToAsset': True})
    assert response.status_code == 409, response.text
    assert response.json()['code'] == 'asset_prompt_conflict'
    assert response.json()['prompt'] == '反推结果'
    assert next(a for a in client.get('/api/v1/assets', headers=owner).json() if a['id'] == asset['id'])['prompt'] == '并发新值'


def test_legacy_interrogation_save_succeeds_when_unchanged(client, monkeypatch):
    from app.services import image_provider
    owner = _login(client, 'legacy-interrogation-success')
    image = io.BytesIO()
    Image.new('RGB', (3, 4)).save(image, format='PNG')
    asset = client.post('/api/v1/assets', headers=owner, files={'file': ('test.png', image.getvalue(), 'image/png')}).json()
    monkeypatch.setattr(image_provider, 'interrogate_image', lambda *args, **kwargs: '反推结果')
    response = client.post('/api/v1/ai/image-interrogate', headers=owner, json={'assetId': asset['id'], 'saveToAsset': True})
    assert response.status_code == 200, response.text
    assert next(a for a in client.get('/api/v1/assets', headers=owner).json() if a['id'] == asset['id'])['prompt'] == '反推结果'
