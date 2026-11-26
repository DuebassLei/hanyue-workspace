def test_shared_defaults_are_saved_compiled_and_frozen(client, monkeypatch):
    from app.core import queue
    from app.core.db import SessionLocal
    from app.services import image_provider
    from app import models
    monkeypatch.setattr(queue, 'dispatch', lambda *args, **kwargs: True)
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda *args: {'modelId': 'model-a', 'supportedImageSizes': {'3:4': '768x1024'}})
    token = client.post('/api/v1/auth/login', json={'subject': 'shared-defaults', 'displayName': 'shared-defaults'}).json()['token']
    headers = {'Authorization': f'Bearer {token}'}
    project = client.post('/api/v1/ai/image-studio/projects', headers=headers, json={'title': '图'}).json()
    url = '/api/v1/ai/image-studio/projects/' + project['id']
    defaults = {'pose': {'prompt': '坐姿'}, 'style': {'prompt': '水彩'}}
    pages = [{'subject': '猫', 'pageSelections': {'pose': None}}, {'subject': '狗', 'pageSelections': {'pose': {'prompt': '奔跑'}}}]
    saved = client.put(url, headers=headers, json={'title': '图', 'revision': 1, 'sharedSelections': defaults, 'pages': pages})
    assert saved.status_code == 200, saved.text
    saved = saved.json()
    assert saved['sharedSelections'] == defaults
    assert client.get(url, headers=headers).json()['sharedSelections'] == defaults
    expected = client.post('/api/v1/ai/image-studio/preview', headers=headers, json={'subject': '猫', 'selections': defaults, 'pageSelections': {'pose': None}}).json()['prompt']
    first = client.post(url + '/pages/' + saved['pages'][0]['id'] + '/generate', headers=headers, json={'revision': 2, 'expectedPrompt': expected})
    assert first.status_code == 202, first.text
    batch = client.post(url + '/batches', headers=headers, json={'revision': 2, 'idempotencyKey': 'shared', 'pageIds': [p['id'] for p in saved['pages']]})
    assert batch.status_code == 202, batch.text
    updated = client.put(url, headers=headers, json={'title': '图', 'revision': 2, 'sharedSelections': {'style': {'prompt': '油画'}}, 'pages': saved['pages']})
    assert updated.status_code == 200
    assert client.post(url + '/pages/' + saved['pages'][0]['id'] + '/generate', headers=headers, json={'revision': 2}).status_code == 409
    with SessionLocal() as db:
        single = db.get(models.BackgroundJob, first.json()['jobId']).payload
        batch_jobs = [db.get(models.BackgroundJob, item['jobId']).payload for item in batch.json()['jobs']]
        assert single['prompt'] == batch_jobs[0]['prompt'] == expected
        assert '奔跑' in batch_jobs[1]['prompt'] and '水彩' in batch_jobs[1]['prompt']
        assert single['studioSnapshot']['scene']['selections'] == defaults
        assert single['studioSnapshot']['sharedSelections'] == defaults
        assert batch_jobs[1]['studioSnapshot']['sharedSelections'] == defaults


def test_shared_defaults_merge_legacy_values_before_explicit_page_override():
    from app.modules.ai_images import _project_page_scene
    from app.services.image_studio_compiler import compile_prompt
    shared = {'pose': {'prompt': '共享姿势'}, 'style': {'prompt': '共享画风'}}
    page = {'subject': '猫', 'selections': {'pose': {'prompt': '旧草稿姿势'}}, 'pageSelections': {'style': None}}
    scene = _project_page_scene(page, shared).model_dump(by_alias=True)
    assert compile_prompt(scene)['prompt'] == '画面内容：猫。\n姿势：旧草稿姿势。'
    assert shared['pose']['prompt'] == '共享姿势'
    # An explicit null in a legacy page was an intentional absent selection,
    # not an instruction to inherit a newly introduced project default.
    legacy_null = _project_page_scene({'subject': '猫', 'selections': {'pose': None}}, shared)
    assert compile_prompt(legacy_null.model_dump(by_alias=True))['prompt'] == '画面内容：猫。\n画风：共享画风。'


def test_old_page_selections_and_omitted_shared_defaults_remain_compatible(client):
    token = client.post('/api/v1/auth/login', json={'subject': 'shared-legacy', 'displayName': 'shared-legacy'}).json()['token']
    headers = {'Authorization': f'Bearer {token}'}
    project = client.post('/api/v1/ai/image-studio/projects', headers=headers, json={'title': '图'}).json()
    url = '/api/v1/ai/image-studio/projects/' + project['id']
    shared = {'style': {'prompt': '水彩'}}
    page = {'subject': '猫', 'selections': {'pose': {'prompt': '坐姿'}}}
    saved = client.put(url, headers=headers, json={'title': '图', 'revision': 1, 'sharedSelections': shared, 'pages': [page]}).json()
    again = client.put(url, headers=headers, json={'title': '图', 'revision': 2, 'pages': saved['pages']})
    assert again.status_code == 200
    assert again.json()['sharedSelections'] == shared
    assert again.json()['pages'][0]['selections'] == page['selections']
    assert client.put(url, headers=headers, json={'title': '图', 'revision': 3, 'sharedSelections': {'unknown': None}, 'pages': []}).status_code == 422


def test_projects_are_private_and_reject_stale_edits(client):
    def headers(subject):
        response = client.post('/api/v1/auth/login', json={'subject': subject, 'displayName': subject})
        return {'Authorization': f"Bearer {response.json()['token']}"}
    owner, other = headers('studio-project-owner'), headers('studio-project-other')
    created = client.post('/api/v1/ai/image-studio/projects', headers=owner, json={'title': '我的套图'})
    assert created.status_code == 201, created.text
    project = created.json()
    url = '/api/v1/ai/image-studio/projects/' + project['id']
    assert client.get(url, headers=other).status_code == 404
    updated = client.put(url, headers=owner, json={'title': '新标题', 'revision': project['revision'], 'pages': [{'subject': '猫'}]})
    assert updated.status_code == 200, updated.text
    assert updated.json()['pages'][0]['subject'] == '猫'
    assert client.put(url, headers=owner, json={'title': '旧编辑', 'revision': project['revision'], 'pages': []}).status_code == 409
    assert client.get(url, headers=owner).json()['title'] == '新标题'


def test_project_can_save_blank_page_as_draft(client):
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-blank-draft', 'displayName': 'studio-blank-draft'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    project = client.post('/api/v1/ai/image-studio/projects', headers=headers, json={'title': '草稿'}).json()
    response = client.put('/api/v1/ai/image-studio/projects/' + project['id'], headers=headers,
                          json={'title': '草稿', 'revision': project['revision'], 'pages': [{'subject': ''}]})
    assert response.status_code == 200, response.text
    assert response.json()['pages'][0]['subject'] == ''


def test_project_list_only_returns_owned_projects(client):
    def headers(subject):
        response = client.post('/api/v1/auth/login', json={'subject': subject, 'displayName': subject})
        return {'Authorization': f"Bearer {response.json()['token']}"}
    owner, other = headers('studio-list-owner'), headers('studio-list-other')
    project = client.post('/api/v1/ai/image-studio/projects', headers=owner, json={'title': '项目 A'}).json()
    client.post('/api/v1/ai/image-studio/projects', headers=other, json={'title': '项目 B'})
    response = client.get('/api/v1/ai/image-studio/projects', headers=owner)
    assert response.status_code == 200
    assert [item['id'] for item in response.json()['items']] == [project['id']]


def test_generation_is_bound_to_model_used_for_size_validation(client, monkeypatch):
    from app.services import image_provider
    from app.core import queue
    calls = []
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda db, uid, model_id=None: {'modelId': 'model-a', 'supportedImageSizes': {'3:4': '768x1024'}})
    monkeypatch.setattr(queue, 'enqueue', lambda db, **kwargs: calls.append(kwargs) or 'job-1')
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-frozen-model', 'displayName': 'studio-frozen-model'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    response = client.post('/api/v1/ai/image-studio/generations', headers=headers, json={'scene': {'subject': '猫'}})
    assert response.status_code == 202
    assert calls[0]['payload']['modelId'] == 'model-a'
    assert calls[0]['payload']['exactAspect'] is True


def test_studio_generation_keeps_negative_prompt_and_seed_in_snapshot(client, monkeypatch):
    from app.services import image_provider
    from app.core import queue
    calls = []
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda *args: {'modelId': 'model-a', 'supportedImageSizes': {'3:4': '768x1024'}})
    monkeypatch.setattr(queue, 'enqueue', lambda db, **kwargs: calls.append(kwargs) or 'job-1')
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-negative', 'displayName': 'studio-negative'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    result = client.post('/api/v1/ai/image-studio/generations', headers=headers, json={
        'scene': {'subject': '猫', 'negativePrompt': '模糊', 'seed': 42},
    })
    assert result.status_code == 202, result.text
    assert calls[0]['payload']['negativePrompt'] == '模糊'
    assert calls[0]['payload']['seed'] == 42
    assert calls[0]['payload']['studioSnapshot']['scene']['negativePrompt'] == '模糊'


def test_studio_reference_roles_validate_ownership_and_model_capability(client, monkeypatch):
    from app.services import image_provider
    from app.core import queue
    calls = []
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda *args: {'modelId': 'model-a', 'supportedImageSizes': {'3:4': '768x1024'}})
    monkeypatch.setattr(image_provider, 'provider_supports_edits', lambda *args: False)
    monkeypatch.setattr(queue, 'enqueue', lambda db, **kwargs: calls.append(kwargs) or 'job-1')
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-ref-owner', 'displayName': 'studio-ref-owner'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    result = client.post('/api/v1/ai/image-studio/generations', headers=headers, json={
        'scene': {'subject': '猫', 'references': [{'role': 'pose', 'assetId': 'not-owned'}]},
    })
    assert result.status_code == 404
    assert not calls


def test_reference_probe_failure_does_not_retry_without_images(client, monkeypatch):
    import io
    from PIL import Image
    from app.core import queue
    from app.core.db import SessionLocal
    from app import models
    from app.services import image_provider, job_runner
    monkeypatch.setattr(queue, 'dispatch', lambda *args, **kwargs: True)
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda *args: {'modelId': 'model-a', 'supportedImageSizes': {'3:4': '768x1024'}})
    monkeypatch.setattr(image_provider, 'provider_supports_edits', lambda *args: None)
    monkeypatch.setattr(image_provider, 'edits_probe_snapshot', lambda *args: None)
    monkeypatch.setattr(image_provider, 'mark_edits_unsupported', lambda *args: None)
    calls = []
    def fail(*args, **kwargs):
        calls.append(kwargs.get('reference_images'))
        raise image_provider.ImageProviderUnavailable('edits_unsupported', '不支持')
    monkeypatch.setattr(image_provider, 'generate_images', fail)
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-reference-probe', 'displayName': 'studio-reference-probe'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    image = io.BytesIO(); Image.new('RGB', (3, 4)).save(image, format='PNG')
    upload = client.post('/api/v1/assets', headers=headers, files={'file': ('ref.png', image.getvalue(), 'image/png')})
    assert upload.status_code in (200, 201), upload.text
    body = {'scene': {'subject': '猫', 'references': [{'role': 'pose', 'assetId': upload.json()['id']}]}}
    monkeypatch.setattr(image_provider, 'provider_supports_edits', lambda *args: False)
    assert client.post('/api/v1/ai/image-studio/generations', headers=headers, json=body).status_code == 400
    monkeypatch.setattr(image_provider, 'provider_supports_edits', lambda *args: None)
    response = client.post('/api/v1/ai/image-studio/generations', headers=headers, json=body)
    assert response.status_code == 202, response.text
    job_runner.run_job(response.json()['jobId'])
    with SessionLocal() as db:
        job = db.get(models.BackgroundJob, response.json()['jobId'])
        assert job.status == 'failed'
        assert job.error_code == 'edits_unsupported'
    assert len(calls) == 1 and calls[0]


def test_explicit_reference_probe_does_not_retry_as_text(client, monkeypatch):
    """显式参考图 + 未知能力：探测确认不支持后明确失败，不偷偷改发纯文生图。"""
    import io
    from PIL import Image
    from app.core import queue
    from app.core.db import SessionLocal
    from app import models
    from app.services import image_provider, job_runner
    monkeypatch.setattr(queue, 'dispatch', lambda *args, **kwargs: True)
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda *args: {'modelId': 'model-a', 'supportedImageSizes': {'3:4': '768x1024'}})
    monkeypatch.setattr(image_provider, 'provider_supports_edits', lambda *args: None)
    monkeypatch.setattr(image_provider, 'edits_probe_snapshot', lambda *args: None)
    monkeypatch.setattr(image_provider, 'mark_edits_unsupported', lambda *args: None)
    calls = []
    def fail(*args, **kwargs):
        calls.append(kwargs.get('reference_images'))
        raise image_provider.ImageProviderUnavailable('edits_unsupported', '不支持')
    monkeypatch.setattr(image_provider, 'generate_images', fail)
    login = client.post('/api/v1/auth/login', json={'subject': 'explicit-reference-probe'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    image = io.BytesIO(); Image.new('RGB', (3, 4)).save(image, format='PNG')
    upload = client.post('/api/v1/assets', headers=headers, files={'file': ('ref.png', image.getvalue(), 'image/png')})
    assert upload.status_code in (200, 201), upload.text
    response = client.post('/api/v1/ai/image-studio/generations', headers=headers, json={
        'scene': {'subject': '猫', 'references': [{'role': 'other', 'assetId': upload.json()['id']}]},
        'modelId': 'model-a',
    })
    assert response.status_code == 202, response.text
    job_runner.run_job(response.json()['jobId'])
    with SessionLocal() as db:
        job = db.get(models.BackgroundJob, response.json()['jobId'])
        assert job.status == 'failed' and job.error_code == 'edits_unsupported'
    assert len(calls) == 1 and calls[0]


def test_unknown_explicit_model_does_not_fall_back(client, monkeypatch):
    from app.services import image_provider
    from app.core import queue
    calls = []
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda db, uid, model_id=None: None)
    monkeypatch.setattr(queue, 'enqueue', lambda *a, **kw: calls.append(kw))
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-invalid-model', 'displayName': 'studio-invalid-model'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    response = client.post('/api/v1/ai/image-studio/generations', headers=headers, json={'scene': {'subject': '猫'}, 'modelId': 'missing'})
    assert response.status_code == 400
    assert not calls


def test_blank_project_title_rejected(client):
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-empty-title', 'displayName': 'studio-empty-title'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    assert client.post('/api/v1/ai/image-studio/projects', headers=headers, json={'title': '  '}).status_code == 422


def test_studio_endpoints_require_authentication(client):
    assert client.get('/api/v1/ai/image-studio/catalog', params={'kind': 'pose'}).status_code == 401
    assert client.post('/api/v1/ai/image-studio/preview', json={'subject': '猫'}).status_code == 401
    assert client.post('/api/v1/ai/image-studio/generations', json={'scene': {'subject': '猫'}}).status_code == 401


def test_page_generation_binds_saved_project_version_and_owner(client, monkeypatch):
    from app.core import queue
    from app.services import image_provider
    calls = []
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda *args: {'modelId': 'model-a', 'supportedImageSizes': {'3:4': '768x1024'}})
    monkeypatch.setattr(queue, 'enqueue', lambda db, **kwargs: calls.append(kwargs) or 'job-1')
    def headers(subject):
        response = client.post('/api/v1/auth/login', json={'subject': subject, 'displayName': subject})
        return {'Authorization': f"Bearer {response.json()['token']}"}
    owner, other = headers('studio-page-owner'), headers('studio-page-other')
    project = client.post('/api/v1/ai/image-studio/projects', headers=owner, json={'title': '图'}).json()
    url = '/api/v1/ai/image-studio/projects/' + project['id']
    saved = client.put(url, headers=owner, json={'title': '图', 'revision': 1, 'pages': [{'subject': '猫'}]}).json()
    page_url = url + '/pages/' + saved['pages'][0]['id'] + '/generate'
    assert client.post(page_url, headers=other, json={'revision': 2}).status_code == 404
    assert client.post(page_url, headers=owner, json={'revision': 1}).status_code == 409
    result = client.post(page_url, headers=owner, json={'revision': 2})
    assert result.status_code == 202, result.text
    assert calls[0]['payload']['studioSnapshot']['pageId'] == saved['pages'][0]['id']
    assert calls[0]['payload']['studioSnapshot']['projectRevision'] == 2
    assert calls[0]['payload']['studioSnapshot']['projectId'] == project['id']
    assert calls[0]['payload']['studioSnapshot']['scene']['subject'] == '猫'
    assert client.post(url + '/pages/missing/generate', headers=owner, json={'revision': 2}).status_code == 404
    saved_blank = client.put(url, headers=owner, json={'title': '图', 'revision': 2, 'pages': [{'subject': ''}]}).json()
    blank_url = url + '/pages/' + saved_blank['pages'][0]['id'] + '/generate'
    assert client.post(blank_url, headers=owner, json={'revision': 3}).status_code == 422
    assert len(calls) == 1


def test_page_can_restore_latest_generation_after_reopening(client, monkeypatch):
    from app.core import queue
    from app.services import image_provider
    monkeypatch.setattr(queue, 'dispatch', lambda *args, **kwargs: True)
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda *args: {'modelId': 'model-a', 'supportedImageSizes': {'3:4': '768x1024'}})
    def headers(subject):
        response = client.post('/api/v1/auth/login', json={'subject': subject, 'displayName': subject})
        return {'Authorization': f"Bearer {response.json()['token']}"}
    owner, other = headers('studio-restore-owner'), headers('studio-restore-other')
    project = client.post('/api/v1/ai/image-studio/projects', headers=owner, json={'title': '图'}).json()
    url = '/api/v1/ai/image-studio/projects/' + project['id']
    saved = client.put(url, headers=owner, json={'title': '图', 'revision': 1, 'pages': [{'subject': '猫'}, {'subject': '狗'}]}).json()
    page_url = url + '/pages/' + saved['pages'][0]['id']
    job = client.post(page_url + '/generate', headers=owner, json={'revision': 2}).json()
    assert client.get(page_url + '/jobs/latest', headers=other).status_code == 404
    assert client.get(url + '/pages/' + saved['pages'][1]['id'] + '/jobs/latest', headers=owner).json()['jobId'] is None
    restored = client.get(page_url + '/jobs/latest', headers=owner)
    assert restored.status_code == 200, restored.text
    assert restored.json()['jobId'] == job['jobId']
    saved_again = client.put(url, headers=owner, json={'title': '图', 'revision': 2, 'pages': saved['pages']}).json()
    # A previous revision's result must not be presented as the current page result.
    assert client.get(page_url + '/jobs/latest', headers=owner).json()['jobId'] is None
    second_job = client.post(page_url + '/generate', headers=owner, json={'revision': saved_again['revision']}).json()
    assert client.get(page_url + '/jobs/latest', headers=owner).json()['jobId'] == second_job['jobId']


def test_planner_rejects_unlisted_catalog_ids(client, monkeypatch):
    from app.services import ai_gateway
    async def generate(*args, **kwargs):
        return {'text': '{"pages":[{"subject":"猫","selections":{"pose":"made-up"}}]}', 'modelId': 'test', 'modelCode': 'test'}
    monkeypatch.setattr(ai_gateway, 'generate_text', generate)
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-planner', 'displayName': 'studio-planner'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    response = client.post('/api/v1/ai/image-studio/plan', headers=headers, json={'theme': '猫', 'pageCount': 1})
    assert response.status_code == 502, response.text


def test_planner_limits_candidates_and_rejects_unoffered_ids(client, monkeypatch):
    import json
    from app.services import ai_gateway, image_studio_reference_catalog

    def catalog(kind):
        return [{'id': f'{kind}:{i}', 'kind': kind, 'name': '猫' if i == 199 else f'其他{i}', 'prompt': f'prompt {i}'} for i in range(200)]

    seen = []
    async def generate(*args, **kwargs):
        candidates = json.loads(kwargs['prompt'])['candidates']
        seen.append(candidates)
        chosen = 'pose:0' if len(seen) == 2 else candidates['pose'][0]['id']
        return {'text': json.dumps({'pages': [{'subject': '猫', 'selections': {'pose': chosen}}]}), 'modelId': 'test'}

    monkeypatch.setattr(image_studio_reference_catalog, 'all_catalog', catalog)
    monkeypatch.setattr(ai_gateway, 'generate_text', generate)
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-plan-bounded', 'displayName': 'studio-plan-bounded'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    url = '/api/v1/ai/image-studio/plan'
    assert client.post(url, headers=headers, json={'theme': '猫', 'pageCount': 1}).status_code == 200
    assert all(len(items) <= 32 for items in seen[0].values())
    assert seen[0]['pose'][0]['id'] == 'pose:199'
    assert all(item['id'] != 'pose:0' for item in seen[0]['pose'])
    assert client.post(url, headers=headers, json={'theme': '猫', 'pageCount': 1}).status_code == 502


def test_planner_returns_editable_pages_with_server_catalog_traits(client, monkeypatch):
    import json
    from app.services import ai_gateway
    async def generate(*args, **kwargs):
        candidates = json.loads(kwargs['prompt'])['candidates']
        return {'text': json.dumps({'pages': [{'subject': '猫在读书', 'selections': {'pose': candidates['pose'][0]['id']}}]}), 'modelId': 'test', 'modelCode': 'demo'}
    monkeypatch.setattr(ai_gateway, 'generate_text', generate)
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-plan-valid', 'displayName': 'studio-plan-valid'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    response = client.post('/api/v1/ai/image-studio/plan', headers=headers, json={'theme': '猫', 'pageCount': 1})
    assert response.status_code == 200, response.text
    assert response.json()['pages'][0]['subject'] == '猫在读书'
    assert response.json()['pages'][0]['selections']['pose']['prompt']
    assert response.json()['pages'][0]['selections']['pose']['catalogId']
    assert response.json()['modelCode'] == 'demo'


def test_planner_accepts_single_json_fence_and_rejects_invalid_output(client, monkeypatch):
    from app.services import ai_gateway

    text = ''
    async def generate(*args, **kwargs):
        return {'text': text, 'modelId': 'test', 'modelCode': 'demo'}

    monkeypatch.setattr(ai_gateway, 'generate_text', generate)
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-plan-fence', 'displayName': 'studio-plan-fence'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    valid = '{"pages":[{"subject":"猫","selections":{}}]}'
    for text in (valid, f'```json\n{valid}\n```', f' \n```json\r\n{valid}\r\n``` \n'):
        response = client.post('/api/v1/ai/image-studio/plan', headers=headers, json={'theme': '猫', 'pageCount': 1})
        assert response.status_code == 200, response.text
        assert response.json()['pages'][0]['subject'] == '猫'
    for text in (
        f'Here is the plan:\n```json\n{valid}\n```',
        f'```json\n{valid}\n```\nExplanation',
        f'```json\n{valid}\n```\n```json\n{valid}\n```',
        f'```\n{valid}\n```',
        '```json\n{"pages":[{"subject":"猫","unexpected":true}]}\n```',
        '```json\n{"pages":[{"subject":"猫","selections":{"pose":"made-up"}}]}\n```',
        '```json\n{"pages":[]}\n```',
        '```json\n{"pages":[{"subject":"猫"},{"subject":"狗"}]}\n```',
        '```json\n{"pages":[{"subject":"猫"}],"unexpected":true}\n```',
        '```json\n{"pages":\n```',
    ):
        response = client.post('/api/v1/ai/image-studio/plan', headers=headers, json={'theme': '猫', 'pageCount': 1})
        assert response.status_code == 502, response.text
        assert response.json()['code'] == 'invalid_model_output'


def test_project_archive_requires_owner_and_finished_images(client):
    def headers(subject):
        response = client.post('/api/v1/auth/login', json={'subject': subject, 'displayName': subject})
        return {'Authorization': f"Bearer {response.json()['token']}"}
    owner, other = headers('studio-archive-owner'), headers('studio-archive-other')
    project = client.post('/api/v1/ai/image-studio/projects', headers=owner, json={'title': '套图'}).json()
    url = '/api/v1/ai/image-studio/projects/' + project['id'] + '/originals.zip'
    assert client.get(url, headers=other).status_code == 404
    assert client.get(url, headers=owner).status_code == 409


def test_project_archive_contains_originals_in_page_order(client, monkeypatch):
    import io
    import zipfile
    from PIL import Image
    from app.core import queue
    from app.services import image_provider, job_runner
    monkeypatch.setattr(queue, 'dispatch', lambda *args, **kwargs: True)
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda *args: {'modelId': 'model-a', 'supportedImageSizes': {'3:4': '768x1024'}})
    monkeypatch.setattr(image_provider, 'provider_supports_edits', lambda *args: None)
    image = io.BytesIO(); Image.new('RGB', (3, 4)).save(image, format='PNG')
    monkeypatch.setattr(image_provider, 'generate_images', lambda *args, **kwargs: [(image.getvalue(), 'image/png')])
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-archive-content', 'displayName': 'studio-archive-content'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    project = client.post('/api/v1/ai/image-studio/projects', headers=headers, json={'title': '套图'}).json()
    url = '/api/v1/ai/image-studio/projects/' + project['id']
    saved = client.put(url, headers=headers, json={'title': '套图', 'revision': 1, 'pages': [{'subject': '猫'}, {'subject': '狗'}]}).json()
    for page in saved['pages']:
        response = client.post(url + '/pages/' + page['id'] + '/generate', headers=headers, json={'revision': 2})
        assert response.status_code == 202, response.text
        job_runner.run_job(response.json()['jobId'])
    archive = client.get(url + '/originals.zip', headers=headers)
    assert archive.status_code == 200, archive.text
    with zipfile.ZipFile(io.BytesIO(archive.content)) as zipped:
        assert zipped.namelist() == ['01-01.png', '02-01.png']
        assert zipped.read('01-01.png') == image.getvalue()
    updated = client.put(url, headers=headers, json={'title': '套图', 'revision': 2, 'pages': saved['pages']})
    assert updated.status_code == 200
    assert client.get(url + '/originals.zip', headers=headers).status_code == 409


def test_project_pages_have_stable_ids_and_duplicate_ids_are_rejected(client):
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-page-id', 'displayName': 'studio-page-id'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    project = client.post('/api/v1/ai/image-studio/projects', headers=headers, json={'title': '图'}).json()
    url = '/api/v1/ai/image-studio/projects/' + project['id']
    saved = client.put(url, headers=headers, json={'title': '图', 'revision': 1, 'pages': [{'subject': '一'}, {'subject': '二'}]}).json()
    first, second = saved['pages']
    assert first['id'] and second['id'] and first['id'] != second['id']
    updated = client.put(url, headers=headers, json={'title': '图', 'revision': 2, 'pages': [second, first]})
    assert updated.status_code == 200, updated.text
    assert [page['id'] for page in updated.json()['pages']] == [second['id'], first['id']]
    duplicate = client.put(url, headers=headers, json={'title': '图', 'revision': 3, 'pages': [first, first]})
    assert duplicate.status_code == 422


def test_catalog_item_requires_auth_and_resolves_real_identity(client):
    base = '/api/v1/ai/image-studio/catalog'
    assert client.get(base + '/item', params={'kind': 'pose', 'id': 'builtin:pose:sitting'}).status_code == 401
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-catalog-item', 'displayName': 'studio-catalog-item'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    item = client.get(base + '/item', headers=headers, params={'kind': 'pose', 'id': 'builtin:pose:sitting'})
    assert item.status_code == 200
    assert item.json()['id'] == 'builtin:pose:sitting'
    assert client.get(base + '/item', headers=headers, params={'kind': 'clothes', 'id': 'builtin:pose:sitting'}).status_code == 404


def test_catalog_provides_all_six_searchable_text_categories(client):
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-catalog', 'displayName': 'studio-catalog'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    for kind in ('pose', 'clothes', 'portrait', 'style', 'color', 'layout'):
        response = client.get('/api/v1/ai/image-studio/catalog', headers=headers, params={'kind': kind})
        assert response.status_code == 200
        items = response.json()['items']
        assert items and all(item['kind'] == kind and item['prompt'] and item['id'].startswith(('builtin:', 'reference:')) for item in items)
        assert any(item['id'].startswith('builtin:') for item in items)
    response = client.get('/api/v1/ai/image-studio/catalog', headers=headers, params={'kind': 'pose', 'q': '坐'})
    # 搜索还匹配目录内部分类和标签，不要求文字出现在展示字段中。
    assert response.status_code == 200
    assert any('坐' in item['name'] for item in response.json()['items'])


def test_compiled_prompt_respects_studio_safety_limit(client):
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-prompt-limit', 'displayName': 'studio-prompt-limit'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    payload = {'subject': '猫', 'selections': {kind: {'prompt': 'a' * 2000} for kind in ('pose', 'clothes', 'portrait', 'style', 'sceneStyle', 'color', 'layout')}}
    assert client.post('/api/v1/ai/image-studio/preview', headers=headers, json=payload).status_code == 422


def test_preview_compiles_scene_with_page_overrides(client):
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-preview', 'displayName': 'studio-preview'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    response = client.post('/api/v1/ai/image-studio/preview', headers=headers, json={
        'subject': '猫在看书',
        'selections': {'pose': {'prompt': '坐姿'}, 'color': {'prompt': '暖黄色'}},
        'pageSelections': {'pose': {'prompt': '侧坐'}},
    })
    assert response.status_code == 200, response.text
    assert response.json()['prompt'] == '画面内容：猫在看书。\n姿势：侧坐。\n主题色：暖黄色。'


def test_preview_rejects_unknown_selection_and_blank_subject(client):
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-preview-validation', 'displayName': 'studio-preview-validation'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    for payload in ({'subject': ' '}, {'subject': '猫', 'selections': {'unknown': {'prompt': 'x'}}}):
        assert client.post('/api/v1/ai/image-studio/preview', headers=headers, json=payload).status_code == 422


def test_structured_submission_queues_same_prompt_as_preview(client, monkeypatch):
    from app.core import queue
    from app.services import image_provider
    captured = {}
    monkeypatch.setattr(queue, 'enqueue', lambda db, **kwargs: captured.update(kwargs) or 'job-1')
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda *args: {'modelId': 'model-a', 'supportedImageSizes': {'3:4': '768x1024'}})
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-submit', 'displayName': 'studio-submit'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    scene = {'subject': '夜空中的猫', 'selections': {'style': {'prompt': '水彩'}}}
    preview = client.post('/api/v1/ai/image-studio/preview', headers=headers, json=scene)
    result = client.post('/api/v1/ai/image-studio/generations', headers=headers, json={'scene': scene})
    assert result.status_code == 202, result.text
    assert captured['payload']['prompt'] == preview.json()['prompt']
    assert captured['payload']['studioSnapshot']['scene']['subject'] == '夜空中的猫'


def test_generation_snapshot_is_returned_in_job_result(client, monkeypatch):
    import io
    from PIL import Image
    from app.core import queue
    from app.core.db import SessionLocal
    from app import models
    from app.services import image_provider, job_runner
    monkeypatch.setattr(queue, 'dispatch', lambda *args, **kwargs: True)
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda *args: {'modelId': 'model-a', 'supportedImageSizes': {'3:4': '768x1024'}})
    monkeypatch.setattr(image_provider, 'provider_supports_edits', lambda *args: None)
    image = io.BytesIO()
    Image.new('RGB', (3, 4)).save(image, format='PNG')
    monkeypatch.setattr(image_provider, 'generate_images', lambda *args, **kwargs: [(image.getvalue(), 'image/png')])
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-job-snapshot', 'displayName': 'studio-job-snapshot'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    response = client.post('/api/v1/ai/image-studio/generations', headers=headers, json={'scene': {'subject': '猫'}})
    assert response.status_code == 202, response.text
    job_id = response.json()['jobId']
    job_runner.run_job(job_id)
    with SessionLocal() as db:
        job = db.get(models.BackgroundJob, job_id)
        assert job.status == 'succeeded', job.error_message
        assert job.result['studioSnapshot']['scene']['subject'] == '猫'


def test_project_saved_selection_is_not_affected_by_later_edit(client):
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-project-versions', 'displayName': 'studio-project-versions'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    project = client.post('/api/v1/ai/image-studio/projects', headers=headers, json={'title': '图'}).json()
    url = '/api/v1/ai/image-studio/projects/' + project['id']
    first = client.put(url, headers=headers, json={'title': '图', 'revision': 1, 'pages': [{'subject': '第一页'}]}).json()
    second = client.put(url, headers=headers, json={'title': '图', 'revision': 2, 'pages': [{'subject': '第二页'}]}).json()
    assert first['pages'][0]['subject'] == '第一页'
    assert second['pages'][0]['subject'] == '第二页'


def test_structured_submission_rejects_unconfirmed_ratio(client, monkeypatch):
    from app.core import queue
    from app.services import image_provider
    calls = []
    monkeypatch.setattr(queue, 'enqueue', lambda *args, **kwargs: calls.append(kwargs))
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda *args: {'modelId': 'model-a', 'supportedImageSizes': {'1:1': '1024x1024'}})
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-ratio', 'displayName': 'studio-ratio'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    response = client.post('/api/v1/ai/image-studio/generations', headers=headers, json={'scene': {'subject': '猫'}, 'aspectRatio': '3:4'})
    assert response.status_code == 400
    assert not calls


def test_structured_submission_rejects_preview_out_of_date(client, monkeypatch):
    from app.core import queue
    from app.services import image_provider
    calls = []
    monkeypatch.setattr(queue, 'enqueue', lambda *args, **kwargs: calls.append(kwargs))
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda *args: {'modelId': 'model-a', 'supportedImageSizes': {'3:4': '768x1024'}})
    login = client.post('/api/v1/auth/login', json={'subject': 'studio-stale', 'displayName': 'studio-stale'})
    headers = {'Authorization': f"Bearer {login.json()['token']}"}
    response = client.post('/api/v1/ai/image-studio/generations', headers=headers, json={
        'scene': {'subject': '新主题'}, 'expectedPrompt': '画面内容：旧主题。',
    })
    assert response.status_code == 409
    assert not calls


def test_batch_idempotency_and_atomic_validation(client, monkeypatch):
    from app.core import queue
    from app.services import image_provider
    from app.core.db import SessionLocal
    from app import models
    from sqlalchemy import select
    monkeypatch.setattr(queue, 'dispatch', lambda *args, **kwargs: True)
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda *args: {'modelId': 'model-a', 'supportedImageSizes': {'3:4': '768x1024'}})
    def headers(name):
        token = client.post('/api/v1/auth/login', json={'subject': name, 'displayName': name}).json()['token']
        return {'Authorization': f'Bearer {token}'}
    owner, other = headers('batch-owner'), headers('batch-other')
    project = client.post('/api/v1/ai/image-studio/projects', headers=owner, json={'title': 'batch'}).json()
    url = '/api/v1/ai/image-studio/projects/' + project['id']
    saved = client.put(url, headers=owner, json={'title': 'batch', 'revision': 1, 'pages': [{'subject': 'cat'}, {'subject': 'dog'}]}).json()
    batch_url = url + '/batches'
    body = {'revision': 2, 'idempotencyKey': 'request-1', 'pageIds': [p['id'] for p in saved['pages']]}
    assert client.post(batch_url, headers=other, json=body).status_code == 404
    invalid = {**body, 'pageIds': [body['pageIds'][0], 'missing']}
    assert client.post(batch_url, headers=owner, json=invalid).status_code == 404
    with SessionLocal() as db:
        assert not db.scalars(select(models.BackgroundJob).where(models.BackgroundJob.payload['studioSnapshot']['projectId'].as_string() == project['id'])).all()
    first = client.post(batch_url, headers=owner, json=body)
    assert first.status_code == 202, first.text
    assert len(first.json()['jobs']) == 2
    assert client.post(batch_url, headers=owner, json=body).json() == first.json()
    assert client.post(batch_url, headers=owner, json={**body, 'aspectRatio': '1:1'}).status_code == 409
    assert client.get(url + '/batches/' + first.json()['batchId'], headers=other).status_code == 404
    assert client.get(url + '/batches/' + first.json()['batchId'], headers=owner).status_code == 200


def test_batch_recovery_redispatches_old_queued_and_preserves_live_running(client, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app import models
    from app.core import queue
    from app.core.db import SessionLocal
    login = client.post('/api/v1/auth/login', json={'subject': 'batch-recovery', 'displayName': 'batch-recovery'}).json()
    headers = {'Authorization': 'Bearer ' + login['token']}
    project = client.post('/api/v1/ai/image-studio/projects', headers=headers, json={'title': 'batch'}).json()
    from app.services import image_provider
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda *args: {'modelId': 'a', 'supportedImageSizes': {'3:4': '768x1024'}})
    monkeypatch.setattr(queue, 'dispatch', lambda *args, **kwargs: False)
    url = '/api/v1/ai/image-studio/projects/' + project['id']
    saved = client.put(url, headers=headers, json={'title': 'batch', 'revision': 1, 'pages': [{'subject': 'cat'}, {'subject': 'dog'}]}).json()
    result = client.post(url + '/batches', headers=headers, json={'revision': 2, 'idempotencyKey': 'recovery', 'pageIds': [x['id'] for x in saved['pages']]}).json()
    first, second = [x['jobId'] for x in result['jobs']]
    old = datetime.now(timezone.utc) - timedelta(hours=1)
    with SessionLocal() as db:
        db.get(models.BackgroundJob, first).created_at = old
        running = db.get(models.BackgroundJob, second)
        running.status, running.started_at = 'running', old
        db.commit()
    dispatched = []
    monkeypatch.setattr(queue, 'dispatch', lambda job_id, **kw: dispatched.append(job_id) or True)
    queue.recover_batch_pending()
    assert first in dispatched and second not in dispatched
    queue.recover_stale_running(lease_seconds=1)
    with SessionLocal() as db:
        assert db.get(models.BackgroundJob, second).status == 'running'


def test_redis_dispatch_uses_atomic_script(monkeypatch):
    from app.core import queue
    calls = []
    class RedisStub:
        def eval(self, *args):
            calls.append(args)
            return 1
    monkeypatch.setattr(queue, 'backend_name', lambda: 'redis')
    monkeypatch.setattr(queue, '_redis_client', lambda: RedisStub())
    assert queue.dispatch('batch-job')
    script = calls[0][0]
    assert 'RPUSH' in script and 'SET' in script and calls[0][1] == 2


def test_recovery_stop_timeout_does_not_spawn_second_thread(monkeypatch):
    from app.core import queue
    class Stuck:
        def is_alive(self): return True
        def join(self, timeout): pass
    import threading
    stop = threading.Event()
    stuck = Stuck()
    monkeypatch.setattr(queue, '_RECOVERY_THREAD', stuck)
    monkeypatch.setattr(queue, '_RECOVERY_STOP', stop)
    queue.stop_batch_recovery()
    queue.start_batch_recovery()
    assert stop.is_set()
    assert queue._RECOVERY_THREAD is stuck


def test_batch_redis_marker_expires_to_allow_crash_recovery(monkeypatch):
    from app.core import queue
    args = []
    class RedisStub:
        def eval(self, *values):
            args.append(values)
            return 1
    monkeypatch.setattr(queue, 'backend_name', lambda: 'redis')
    monkeypatch.setattr(queue, '_redis_client', lambda: RedisStub())
    assert queue.dispatch('job', batch=True)
    assert args[0][-1] == 90
