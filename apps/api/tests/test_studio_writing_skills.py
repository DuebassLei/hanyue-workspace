"""写作工具技能选择、权限和提示词传递。"""
import asyncio
import json

from tests.conftest import login


def test_writing_skill_is_validated_and_passed_to_both_draft_routes(client, monkeypatch):
    from app.services import studio_pipeline as SP

    calls = []
    monkeypatch.setattr(SP.PIPELINE, 'draft', lambda article_id, **kwargs: calls.append((article_id, kwargs)))
    headers = login(client, 'studio-skill-owner')
    other = login(client, 'studio-skill-other')
    skill = client.post('/api/v1/skill-center/skills', headers=headers, json={
        'name': '写作技能测试', 'skillType': 'writing',
        'config': {'styleRules': ['用短句说明事实']},
    })
    assert skill.status_code == 201, skill.text
    skill_id = skill.json()['id']
    created = client.post('/api/v1/studio/articles/new', headers=headers, json={
        'topic': '选题', 'draft': True, 'skillIds': [skill_id],
    })
    assert created.status_code == 200, created.text
    article_id = created.json()['id']
    assert '用短句说明事实' in calls[-1][1]['skill_prompt']
    redraft = client.post(f'/api/v1/studio/articles/{article_id}/draft', headers=headers,
                          json={'skillIds': [skill_id]})
    assert redraft.status_code == 200, redraft.text
    assert '用短句说明事实' in calls[-1][1]['skill_prompt']
    denied = client.post('/api/v1/studio/articles/new', headers=other, json={
        'topic': '选题', 'draft': True, 'skillIds': [skill_id],
    })
    assert denied.status_code == 404
    assert len(calls) == 2
    too_many = client.post(f'/api/v1/studio/articles/{article_id}/draft', headers=headers,
                           json={'skillIds': ['x'] * 6})
    assert too_many.status_code == 422


def test_pipeline_includes_selected_skill_and_output_rules(client, monkeypatch):
    from app.services import ai_gateway, studio_pipeline as SP

    seen = []
    async def generate(db, **kwargs):
        if kwargs.get('task_type') == 'studio_draft':
            seen.append(kwargs['system_prompt'])
            return {'text': '# 标题\n\n正文。', 'errorCode': None}
        return {'text': json.dumps({'titles': [{'text': '标题', 'hook': 'C'}]}), 'errorCode': None}
    monkeypatch.setattr(ai_gateway, 'generate_text', generate)
    headers = login(client, 'studio-skill-prompt')
    response = client.post('/api/v1/studio/articles/new', headers=headers, json={'topic': '选题'})
    assert response.status_code == 200, response.text
    asyncio.run(SP.PIPELINE._draft(response.json()['id'], {}, skill_prompt='技能规则：只用短句'))
    assert '技能规则：只用短句' in seen[0]
    assert '只输出文章本身的 Markdown' in seen[0]


def test_migrated_styles_and_pet_use_skill_center(client, monkeypatch):
    from app.services import ai_gateway
    seen = []
    async def generate(db, **kwargs):
        seen.append(kwargs['system_prompt'])
        return {'text': '# 标题\n\n正文', 'errorCode': None}
    monkeypatch.setattr(ai_gateway, 'generate_text', generate)
    owner = login(client, 'studio-style-owner')
    other = login(client, 'studio-style-other')
    styles = client.get('/api/v1/studio/state', headers=owner).json()['writerStyles']
    assert len(styles) >= 5
    style_id = styles[0]['value']
    detail = client.get(f'/api/v1/skill-center/skills/{style_id}', headers=owner).json()
    assert detail['skillType'] == 'writing'
    assert client.get(f'/api/v1/skill-center/skills/{style_id}', headers=other).status_code == 404
    updated = client.put(f'/api/v1/skill-center/skills/{style_id}', headers=owner,
                         json={'config': {'instructions': '独特风格指令'}})
    assert updated.status_code == 200
    article = client.post('/api/v1/studio/articles/new', headers=owner,
                          json={'topic': '选题', 'writerStyle': style_id}).json()
    assert article['writerStyle'] == style_id
    pet = client.post('/api/v1/pet/conversations', headers=owner,
                      json={'studioArticleId': article['id'], 'message': '帮我写一篇文章'})
    assert pet.status_code == 201, pet.text
    assert '独特风格指令' in seen[-1]
    assert client.delete(f'/api/v1/skill-center/skills/{style_id}', headers=owner).status_code == 204
    assert style_id not in [s['value'] for s in client.get('/api/v1/studio/state', headers=owner).json()['writerStyles']]
    assert client.get(f'/api/v1/skill-center/skills/{style_id}', headers=owner).status_code == 404


def test_deleted_default_falls_back_and_pet_help_still_works(client):
    from app.core.db import SessionLocal
    from app import models
    headers = login(client, 'studio-deleted-default')
    article = client.post('/api/v1/studio/articles/new', headers=headers, json={'topic': '旧稿'}).json()
    default_id = article['writerStyle']
    assert client.delete(f'/api/v1/skill-center/skills/{default_id}', headers=headers).status_code == 204
    replacement = client.post('/api/v1/studio/articles/new', headers=headers, json={'topic': '新稿'})
    assert replacement.status_code == 200, replacement.text
    assert replacement.json()['writerStyle'] != default_id
    help_response = client.post('/api/v1/pet/conversations', headers=headers,
        json={'studioArticleId': article['id'], 'message': '帮助'})
    assert help_response.status_code == 201, help_response.text
    changed = client.post(f"/api/v1/studio/articles/{article['id']}/writer-style", headers=headers,
                          json={'style': replacement.json()['writerStyle']})
    assert changed.status_code == 200


def test_create_without_available_styles_returns_clear_error(client):
    headers = login(client, 'studio-no-styles')
    styles = client.get('/api/v1/studio/state', headers=headers).json()['writerStyles']
    for style in styles:
        assert client.delete(f"/api/v1/skill-center/skills/{style['value']}", headers=headers).status_code == 204
    response = client.post('/api/v1/studio/articles/new', headers=headers, json={'topic': '无风格'})
    assert response.status_code == 400
    assert response.json()['code'] == 'invalid_writer_style'
    assert '没有可用写作风格' in response.json()['message']


def test_legacy_article_is_migrated_when_opened(client):
    from app.core.db import SessionLocal
    from app import models
    headers = login(client, 'studio-legacy-migration')
    article = client.post('/api/v1/studio/articles/new', headers=headers, json={'topic': '旧稿'}).json()
    with SessionLocal() as db:
        row = db.get(models.StudioArticle, article['id'])
        db.delete(db.get(models.AppSetting, f'studio.styles.{row.owner_user_id}'))
        # Simulate an old database before the user has ever migrated.
        for skill in db.query(models.AuthorSkill).filter_by(owner_user_id=row.owner_user_id).all():
            db.delete(skill)
        row.writer_style = 'review'
        db.commit()
    result = client.get(f"/api/v1/studio/articles/{article['id']}", headers=headers)
    assert result.status_code == 200
    style_id = result.json()['writerStyle']
    assert style_id != 'review'
    assert style_id in [s['value'] for s in client.get('/api/v1/studio/state', headers=headers).json()['writerStyles']]
