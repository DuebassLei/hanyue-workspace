def test_studio_reference_is_not_discarded_if_capability_changes_after_submission(client, monkeypatch):
    import io
    from PIL import Image
    from app.core import queue
    from app.core.db import SessionLocal
    from app import models
    from app.services import image_provider, job_runner

    monkeypatch.setattr(queue, 'dispatch', lambda *args, **kwargs: True)
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda *args: {
        'modelId': 'model-a', 'supportedImageSizes': {'3:4': '768x1024'},
    })
    capability = {'value': None}
    monkeypatch.setattr(image_provider, 'provider_supports_edits', lambda *args: capability['value'])
    calls = []
    monkeypatch.setattr(image_provider, 'generate_images', lambda *args, **kwargs: calls.append(kwargs) or [(b'image', 'image/png')])
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-capability-race', 'displayName': 'studio-capability-race'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    image = io.BytesIO()
    Image.new('RGB', (3, 4)).save(image, format='PNG')
    upload = client.post('/api/v1/assets', headers=headers, files={'file': ('ref.png', image.getvalue(), 'image/png')})
    assert upload.status_code in (200, 201), upload.text
    response = client.post('/api/v1/ai/image-studio/generations', headers=headers, json={
        'scene': {'subject': '猫', 'references': [{'role': 'pose', 'assetId': upload.json()['id']}]},
    })
    assert response.status_code == 202, response.text
    capability['value'] = False
    job_runner.run_job(response.json()['jobId'])
    with SessionLocal() as db:
        job = db.get(models.BackgroundJob, response.json()['jobId'])
        assert job.status == 'failed'
        assert job.error_code == 'edits_unsupported'
    assert not calls
