from sqlalchemy import select
from .conftest import login


def test_manifest_access_revision_and_page_order(client):
    from app import models
    from app.core.db import SessionLocal
    owner = login(client, 'manifest-owner')
    other = login(client, 'manifest-other')
    member = login(client, 'manifest-member', role='member')
    with SessionLocal() as db:
        user = db.scalar(select(models.User).where(models.User.auth_subject == 'manifest-owner'))
        db.add(models.ImageStudioProject(id='manifest-project', owner_user_id=user.id, revision=3, title='test', pages=[{'id': 'page-b'}, {'id': 'page-a'}]))
        db.commit()
    url = '/api/v1/ai/image-studio/projects/manifest-project/finished-manifest?revision=3'
    assert client.get(url, headers=other).status_code == 404
    assert client.get(url, headers=member).status_code == 403
    assert client.get(url.replace('revision=3', 'revision=2'), headers=owner).status_code == 409
    response = client.get(url, headers=owner)
    assert response.status_code == 200, response.text
    assert [page['pageId'] for page in response.json()['pages']] == ['page-b', 'page-a']


def test_manifest_latest_results_and_asset_layout_ownership(client):
    from datetime import datetime, timedelta, timezone
    from app import models
    from app.core.db import SessionLocal
    owner = login(client, 'manifest-results-owner')
    login(client, 'manifest-results-other')
    with SessionLocal() as db:
        user = db.scalar(select(models.User).where(models.User.auth_subject == 'manifest-results-owner'))
        other = db.scalar(select(models.User).where(models.User.auth_subject == 'manifest-results-other'))
        workspace = models.Workspace(owner_user_id=user.id, name='manifest')
        db.add(workspace); db.flush()
        db.add(models.ImageStudioProject(id='manifest-results', owner_user_id=user.id, revision=1, pages=[{'id': 'success'}, {'id': 'failed'}]))
        db.add_all([models.Asset(id='manifest-good', owner_user_id=user.id, workspace_id=workspace.id, storage_key='good', mime_type='image/png'), models.Asset(id='manifest-foreign', owner_user_id=other.id, workspace_id=workspace.id, storage_key='foreign', mime_type='image/png')])
        db.add(models.ImageStudioTextLayout(asset_id='manifest-good', owner_user_id=user.id, revision=2, layers={'crop': 'square', 'layers': []}))
        now = datetime.now(timezone.utc)
        def job(id, page, status, assets, created):
            return models.BackgroundJob(id=id, owner_user_id=user.id, queue='image', kind='image-generation', status=status, result={'assetIds': assets}, created_at=created, payload={'studioSnapshot': {'projectId': 'manifest-results', 'pageId': page, 'projectRevision': 1}})
        db.add_all([job('manifest-success', 'success', 'succeeded', ['manifest-good'], now), job('manifest-old', 'failed', 'succeeded', ['manifest-good'], now), job('manifest-new', 'failed', 'failed', [], now + timedelta(seconds=1))])
        db.commit()
    url = '/api/v1/ai/image-studio/projects/manifest-results/finished-manifest?revision=1'
    pages = client.get(url, headers=owner).json()['pages']
    assert pages[0]['assets'] == [{'assetId': 'manifest-good', 'layoutRevision': 2, 'layout': {'crop': 'square', 'layers': []}}]
    assert pages[1]['jobId'] == 'manifest-new' and pages[1]['assets'] == []
    with SessionLocal() as db:
        db.get(models.BackgroundJob, 'manifest-success').result = {'assetIds': ['manifest-foreign']}; db.commit()
    assert client.get(url, headers=owner).status_code == 409
    with SessionLocal() as db:
        db.get(models.BackgroundJob, 'manifest-success').result = {'assetIds': ['manifest-good']}
        db.get(models.ImageStudioTextLayout, 'manifest-good').owner_user_id = other.id
        db.commit()
    assert client.get(url, headers=owner).status_code == 404
    with SessionLocal() as db:
        db.get(models.ImageStudioTextLayout, 'manifest-good').owner_user_id = user.id
        db.get(models.ImageStudioTextLayout, 'manifest-good').layers = {'crop': 'square'}
        db.commit()
    assert client.get(url, headers=owner).status_code == 409
    with SessionLocal() as db:
        db.get(models.ImageStudioProject, 'manifest-results').pages = [None]
        db.commit()
    assert client.get(url, headers=owner).status_code == 409


def test_sqlite_snapshot_remains_consistent_across_concurrent_commit(tmp_path):
    from sqlalchemy import create_engine, event, text
    from sqlalchemy.orm import Session
    from app.core.db import Base
    from app import models
    from app.modules.image_studio_finished_manifest import read_manifest
    engine = create_engine(f'sqlite:///{(tmp_path / "snapshot.db").as_posix()}')
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql('PRAGMA journal_mode=WAL')
    with Session(engine) as db:
        db.add(models.User(id='owner', auth_subject='snapshot-owner', display_name='test'))
        db.add(models.ImageStudioProject(id='project', owner_user_id='owner', revision=1, title='t', pages=[{'id': 'page'}]))
        db.add(models.BackgroundJob(id='job', owner_user_id='owner', queue='image', kind='image-generation', status='failed', result={}, payload={'studioSnapshot': {'projectId': 'project', 'pageId': 'page', 'projectRevision': 1}}))
        db.commit()
    changed = []
    def update_after_project(conn, cursor, statement, parameters, context, executemany):
        if not changed and 'FROM image_studio_projects' in statement:
            changed.append(True)
            with engine.begin() as writer:
                writer.execute(text("UPDATE background_jobs SET status='running' WHERE id='job'"))
    event.listen(engine, 'after_cursor_execute', update_after_project)
    with engine.connect() as conn:
        conn.exec_driver_sql('BEGIN')
        with Session(bind=conn) as db:
            result = read_manifest(db, 'project', 'owner', 1)
        conn.rollback()
    event.remove(engine, 'after_cursor_execute', update_after_project)
    assert changed and result['pages'][0]['status'] == 'failed'
    with engine.connect() as conn:
        assert conn.execute(text("SELECT status FROM background_jobs WHERE id='job'")).scalar_one() == 'running'
    engine.dispose()


def test_finished_manifest_uses_repeatable_read_readonly_snapshot_on_postgres(monkeypatch):
    """PostgreSQL 上不再直接 503：用 REPEATABLE READ + READ ONLY 固定快照。

    这里只验证发出的 SQL 与事务边界；真实 PostgreSQL 并发未验证。
    """
    from types import SimpleNamespace
    from app.modules import image_studio_finished_manifest as mod

    issued = []

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def exec_driver_sql(self, sql):
            issued.append(sql)

        def rollback(self):
            issued.append('ROLLBACK')

    engine = SimpleNamespace(dialect=SimpleNamespace(name='postgresql'), connect=lambda: Conn())
    db = SimpleNamespace(get_bind=lambda: engine, rollback=lambda: issued.append('SESSION_ROLLBACK'))
    monkeypatch.setattr(mod, 'Session', lambda *a, **kw: __import__('contextlib').nullcontext(None))
    monkeypatch.setattr(mod, 'read_manifest', lambda *a, **kw: {'revision': 1, 'pages': []})

    result = mod.finished_manifest('project', SimpleNamespace(id='owner'), db, revision=1)
    assert result == {'revision': 1, 'pages': []}
    assert issued[0] == 'SESSION_ROLLBACK'
    assert issued[1] == 'BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY'
    assert issued[-1] == 'ROLLBACK'


def test_finished_manifest_keeps_plain_begin_on_sqlite(monkeypatch):
    from types import SimpleNamespace
    from app.modules import image_studio_finished_manifest as mod

    issued = []

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def exec_driver_sql(self, sql):
            issued.append(sql)

        def rollback(self):
            issued.append('ROLLBACK')

    engine = SimpleNamespace(dialect=SimpleNamespace(name='sqlite'), connect=lambda: Conn())
    db = SimpleNamespace(get_bind=lambda: engine, rollback=lambda: None)
    monkeypatch.setattr(mod, 'Session', lambda *a, **kw: __import__('contextlib').nullcontext(None))
    monkeypatch.setattr(mod, 'read_manifest', lambda *a, **kw: {'revision': 1, 'pages': []})

    mod.finished_manifest('project', SimpleNamespace(id='owner'), db, revision=1)
    assert issued[0] == 'BEGIN'
