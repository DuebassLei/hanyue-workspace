import pytest


@pytest.mark.parametrize('transactional', [False, True])
def test_submission_preserves_queue_contract(monkeypatch, transactional):
    from app.core import queue
    from app.services import image_job_submission

    calls = []
    marker = object()
    def submit(db, **kwargs):
        calls.append((db, kwargs))
        return marker

    monkeypatch.setattr(queue, 'create_job' if transactional else 'enqueue', submit)
    db = object()
    payload = {'purpose': 'studio-cover', 'exactAspect': True}
    assert image_job_submission.submit(db, owner_user_id='owner', payload=payload, transactional=transactional) is marker
    assert calls == [(db, {
        'owner_user_id': 'owner', 'queue': 'ai-image', 'kind': 'image-generation', 'payload': payload,
    })]


@pytest.mark.parametrize('chain', [False, True])
def test_submission_detaches_nested_payload_before_queue(monkeypatch, chain):
    from app.core import queue
    from app.services import image_job_submission

    captured = {}
    def capture(db, **kwargs):
        captured.update(kwargs)
        return 'job'

    monkeypatch.setattr(queue, 'enqueue_chain' if chain else 'enqueue', capture)
    payload = {'referenceAssetIds': ['first'], 'studioSnapshot': {'scene': {'subject': 'original'}}}
    if chain:
        image_job_submission.submit_chain(object(), owner_user_id='owner', payloads=[payload])
        stored = captured['payloads'][0]
    else:
        image_job_submission.submit(object(), owner_user_id='owner', payload=payload)
        stored = captured['payload']
    payload['referenceAssetIds'].append('later')
    payload['studioSnapshot']['scene']['subject'] = 'changed'
    assert stored == {'referenceAssetIds': ['first'], 'studioSnapshot': {'scene': {'subject': 'original'}}}


def test_submission_allows_kind_override_without_changing_queue(monkeypatch):
    from app.core import queue
    from app.services import image_job_submission

    calls = []
    monkeypatch.setattr(queue, 'enqueue', lambda db, **kwargs: calls.append(kwargs) or 'job-id')
    payload = {'characterId': 'role-1'}

    assert image_job_submission.submit(
        object(), owner_user_id='owner', payload=payload, kind='character.image',
    ) == 'job-id'
    assert calls == [{
        'owner_user_id': 'owner', 'queue': 'ai-image', 'kind': 'character.image', 'payload': payload,
    }]


@pytest.mark.parametrize('purpose', ['studio-cover', 'studio-inline'])
def test_article_jobs_use_common_boundary(monkeypatch, purpose):
    from app.services import image_job_submission, studio_media

    calls = []
    monkeypatch.setattr(image_job_submission, 'submit', lambda db, **kwargs: calls.append(kwargs) or 'job-id')
    assert studio_media._enqueue_image(object(), user_id='owner', prompt='prompt', purpose=purpose,
                                       aspect_ratio='16:9', model_id='model') == 'job-id'
    assert calls == [{'owner_user_id': 'owner', 'payload': {
        'prompt': 'prompt', 'purpose': purpose, 'aspectRatio': '16:9',
        'exactAspect': True, 'modelId': 'model', 'count': 1,
    }}]


def test_chain_submission_keeps_queue_kind_and_order(monkeypatch):
    from app.core import queue
    from app.services import image_job_submission

    calls = []
    monkeypatch.setattr(queue, 'enqueue_chain',
                        lambda db, **kwargs: calls.append((db, kwargs)) or ['job-a', 'job-b'])
    db = object()
    payloads = [{'stickerImageId': 'a'}, {'stickerImageId': 'b'}]
    assert image_job_submission.submit_chain(db, owner_user_id='owner', payloads=payloads) == ['job-a', 'job-b']
    assert calls == [(db, {
        'owner_user_id': 'owner', 'queue': 'ai-image', 'kind': 'image-generation', 'payloads': payloads,
    })]


def test_retired_image_endpoint_no_longer_queues(client, monkeypatch):
    """旧 `/ai/image-generations` 已退役：410，且完全不经过提交边界。"""
    from app.services import image_job_submission

    calls = []
    monkeypatch.setattr(image_job_submission, 'submit',
                        lambda db, **kwargs: calls.append(kwargs) or 'legacy-job')
    token = client.post('/api/v1/auth/login', json={'subject': 'submission-legacy', 'displayName': 'test'}).json()['token']
    response = client.post('/api/v1/ai/image-generations', headers={'Authorization': f'Bearer {token}'},
                           json={'prompt': 'cat', 'aspectRatio': '16:9', 'negativePrompt': 'blur', 'seed': 7})
    assert response.status_code == 410, response.text
    assert response.json()['code'] == 'endpoint_retired'
    assert calls == []


def test_studio_job_uses_common_boundary(client, monkeypatch):
    from app.services import image_job_submission, image_provider

    calls = []
    monkeypatch.setattr(image_job_submission, 'submit', lambda db, **kwargs: calls.append(kwargs) or 'job-id')
    monkeypatch.setattr(image_provider, 'resolve_image_provider', lambda *args: {
        'modelId': 'model', 'supportedImageSizes': {'3:4': '768x1024'},
    })
    token = client.post('/api/v1/auth/login', json={'subject': 'submission-boundary', 'displayName': 'test'}).json()['token']
    response = client.post('/api/v1/ai/image-studio/generations', headers={'Authorization': f'Bearer {token}'},
                           json={'scene': {'subject': 'cat'}})
    assert response.status_code == 202, response.text
    assert response.json() == {'jobId': 'job-id', 'status': 'queued'}
    assert len(calls) == 1
    assert calls[0]['transactional'] is False
    assert calls[0]['payload']['purpose'] == 'image-studio'
    assert calls[0]['payload']['studioSnapshot']['scene']['subject'] == 'cat'
