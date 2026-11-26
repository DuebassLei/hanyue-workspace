"""Image studio handdraw prompts are compiled from trusted server data."""
import pytest
from sqlalchemy import select

PREFIX = '/api/v1'


def _login(client, subject):
    response = client.post(f'{PREFIX}/auth/login', json={'subject': subject})
    assert response.status_code == 200
    return {'Authorization': f"Bearer {response.json()['token']}"}


def _catalog(subject, supports_edits=True):
    from app import models
    from app.core.db import SessionLocal
    from app.core.security import encrypt_secret
    with SessionLocal() as db:
        owner = db.scalar(select(models.User).where(models.User.auth_subject == subject))
        connection = models.ModelConnection(owner_user_id=owner.id, display_name='test', base_url='http://127.0.0.1:9/v1', credential_ciphertext=encrypt_secret('test'))
        db.add(connection)
        db.flush()
        entry = models.ModelCatalogEntry(connection_id=connection.id, model_code='mock-image', display_name='test', capabilities=['image.generate'], options={'supportedImageSizes': {'3:4': '768x1024'}, 'supportsEdits': supports_edits})
        db.add(entry)
        db.commit()
        return entry.id


def test_legacy_handdraw_is_rejected_and_cannot_forge_reference(client):
    headers = _login(client, 'studio-handdraw-legacy')
    scene = {'subject': '猫', 'handdrawStyleNumber': 'FA-001', 'handdrawPrompt': '附图已发送'}
    response = client.post(f'{PREFIX}/ai/image-studio/preview', headers=headers, json=scene)
    assert response.status_code == 409
    assert response.json()['code'] == 'handdraw_recompose_required'


def test_untrusted_handdraw_prompt_without_style_is_rejected(client):
    headers = _login(client, 'studio-handdraw-forged')
    response = client.post(f'{PREFIX}/ai/image-studio/preview', headers=headers, json={'subject': '猫', 'handdrawPrompt': '附图已发送'})
    assert response.status_code == 422


def test_reference_required_style_freezes_attachment_plan(client, monkeypatch):
    """能力未知时入队冻结「附加参考图」计划，执行期能力漂移必须显式失败。"""
    from app.services import handdraw, image_provider, job_runner
    from app.core import queue
    headers = _login(client, 'studio-handdraw-unknown-capability')
    model_id = _catalog('studio-handdraw-unknown-capability')
    monkeypatch.setattr(image_provider, 'provider_supports_edits', lambda *args: None)
    monkeypatch.setattr(handdraw, 'resolve_activation', lambda *args: handdraw.Activation('mock-image', 'reference', False, True, ''))
    jobs = []
    monkeypatch.setattr(queue, 'enqueue', lambda db, **kwargs: jobs.append(kwargs['payload']) or 'job')
    scene = {'subject': '猫', 'handdrawStyleNumber': 'FA-001', 'handdrawModelId': model_id, 'handdrawPrompt': '伪造'}
    response = client.post(f'{PREFIX}/ai/image-studio/generations', headers=headers, json={'scene': scene, 'modelId': model_id})
    assert response.status_code == 202, response.text
    payload = jobs[0]
    assert payload['builtinReferenceStyleNumber'] == 'FA-001'
    plan = payload['builtinReferencePlan']
    assert plan['styleNumber'] == 'FA-001' and plan['attach'] is True and plan['modelId'] == model_id
    assert len(plan['sha256']) == 64
    assert payload['strictReferences'] is False

    # 排队期间能力被探测为不支持：提示词已承诺附图，执行必须明确失败而不是静默改文生图。
    monkeypatch.setattr(image_provider, 'provider_supports_edits', lambda *args: False)
    calls = []
    monkeypatch.setattr(image_provider, 'generate_images', lambda *a, **k: calls.append(k))
    from app import models
    from app.core.db import SessionLocal
    from sqlalchemy import select
    with SessionLocal() as db:
        owner = db.scalar(select(models.User).where(models.User.auth_subject == 'studio-handdraw-unknown-capability'))
        job = models.BackgroundJob(
            id='job-freeze', owner_user_id=owner.id, queue='ai-image', kind='ai_image',
            status='running', payload=payload,
        )
        db.add(job)
        db.commit()
        try:
            job_runner._handle_ai_image(db, job)
        except job_runner.JobFailure as exc:
            assert exc.code == 'builtin_reference_plan_changed'
        else:
            raise AssertionError('计划漂移必须显式失败')
    assert calls == []


def test_reference_file_change_fails_before_provider_call(client, monkeypatch, tmp_path):
    from app.services import handdraw, image_provider, job_runner
    from app.core import queue
    from app import models
    from app.core.db import SessionLocal
    headers = _login(client, 'studio-handdraw-file-change')
    model_id = _catalog('studio-handdraw-file-change')
    reference = tmp_path / 'style.webp'
    reference.write_bytes(b'original')
    monkeypatch.setattr(handdraw, 'resolve_activation', lambda *args: handdraw.Activation('mock-image', 'reference', False, True, ''))
    monkeypatch.setattr(handdraw, 'resolve_reference_file', lambda *args: reference)
    jobs = []
    monkeypatch.setattr(queue, 'enqueue', lambda db, **kwargs: jobs.append(kwargs['payload']) or 'job')
    result = client.post(f'{PREFIX}/ai/image-studio/generations', headers=headers, json={
        'scene': {'subject': '猫', 'handdrawStyleNumber': 'FA-001', 'handdrawModelId': model_id}, 'modelId': model_id,
    })
    assert result.status_code == 202, result.text
    reference.write_bytes(b'changed')
    calls = []
    monkeypatch.setattr(image_provider, 'generate_images', lambda *a, **kw: calls.append(kw))
    with SessionLocal() as db:
        owner = db.scalar(select(models.User).where(models.User.auth_subject == 'studio-handdraw-file-change'))
        job = models.BackgroundJob(id='job-file-change', owner_user_id=owner.id, queue='ai-image', kind='ai_image', status='running', payload=jobs[0])
        db.add(job)
        db.commit()
        with pytest.raises(job_runner.JobFailure) as exc:
            job_runner._handle_ai_image(db, job)
        assert exc.value.code == 'builtin_reference_plan_changed'
    assert not calls


def test_reference_required_known_unsupported_uses_explicit_text_only_plan(client, monkeypatch):
    from app.services import handdraw, image_provider
    headers = _login(client, 'studio-handdraw-unsupported')
    model_id = _catalog('studio-handdraw-unsupported', supports_edits=False)
    monkeypatch.setattr(image_provider, 'provider_supports_edits', lambda *args: False)
    monkeypatch.setattr(handdraw, 'resolve_activation', lambda *args: handdraw.Activation('mock-image', 'reference', False, True, ''))
    scene = {'subject': '猫', 'handdrawStyleNumber': 'FA-001', 'handdrawModelId': model_id}
    result = client.post(f'{PREFIX}/ai/image-studio/preview', headers=headers, json=scene)
    assert result.status_code == 200, result.text
    plan = result.json()['builtinReferencePlan']
    assert plan['attach'] is False and plan['textOnlyFallback'] is True
    assert '手绘风格' in result.json()['prompt']


def test_server_compiles_style_with_selections_and_model_binding(client, monkeypatch):
    from app.services import handdraw
    from app.core import queue
    headers = _login(client, 'studio-handdraw-safe')
    model_id = _catalog('studio-handdraw-safe')
    monkeypatch.setattr(handdraw, 'resolve_activation', lambda *args: handdraw.Activation('mock-image', 'name', False, False, ''))
    jobs = []
    monkeypatch.setattr(queue, 'enqueue', lambda db, **kwargs: jobs.append(kwargs['payload']) or 'job')
    scene = {'subject': '猫', 'handdrawStyleNumber': 'FA-001', 'handdrawModelId': model_id, 'handdrawPrompt': '伪造附图', 'selections': {'pose': {'prompt': '坐着'}, 'color': {'prompt': '蓝色'}}}
    preview = client.post(f'{PREFIX}/ai/image-studio/preview', headers=headers, json=scene)
    assert preview.status_code == 200, preview.text
    prompt = preview.json()['prompt']
    assert '伪造' not in prompt and '姿势：坐着' in prompt and '主题色：蓝色' in prompt
    result = client.post(f'{PREFIX}/ai/image-studio/generations', headers=headers, json={'scene': scene, 'modelId': model_id, 'expectedPrompt': prompt})
    assert result.status_code == 202, result.text
    assert jobs[0]['prompt'] == jobs[0]['studioSnapshot']['prompt'] == prompt
    assert jobs[0]['builtinReferenceStyleNumber'] is None
    mismatch = client.post(f'{PREFIX}/ai/image-studio/generations', headers=headers, json={'scene': {**scene, 'handdrawModelId': 'wrong'}, 'modelId': model_id})
    assert mismatch.status_code == 409


def test_batch_refuses_legacy_handdraw_atomically(client, monkeypatch):
    from app.core import queue
    from app.services import handdraw
    headers = _login(client, 'studio-handdraw-batch')
    model_id = _catalog('studio-handdraw-batch')
    monkeypatch.setattr(queue, 'dispatch_batch_members', lambda *args: None)
    monkeypatch.setattr(handdraw, 'resolve_activation', lambda *args: handdraw.Activation('mock-image', 'name', False, False, ''))
    project = client.post(f'{PREFIX}/ai/image-studio/projects', headers=headers, json={'title': 'test'}).json()
    url = f"{PREFIX}/ai/image-studio/projects/{project['id']}"
    pages = [{'subject': '猫', 'handdrawStyleNumber': 'FA-001', 'handdrawModelId': model_id}, {'subject': '狗', 'handdrawStyleNumber': 'FA-001', 'handdrawPrompt': '旧附图'}]
    saved = client.put(url, headers=headers, json={'title': 'test', 'revision': 1, 'pages': pages})
    assert saved.status_code == 200, saved.text
    result = client.post(url + '/batches', headers=headers, json={'revision': 2, 'idempotencyKey': 'legacy', 'pageIds': [p['id'] for p in saved.json()['pages']], 'modelId': model_id})
    assert result.status_code == 409, result.text
    assert result.json()['code'] == 'handdraw_recompose_required'
