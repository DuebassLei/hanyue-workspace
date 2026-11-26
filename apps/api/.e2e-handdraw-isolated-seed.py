"""Seed only the dedicated handdraw E2E database with a loopback mock model."""
from sqlalchemy import select
from app import models
from app.core.db import SessionLocal
from app.core.security import encrypt_secret

with SessionLocal() as db:
    owner = db.scalar(select(models.User).where(models.User.auth_subject == 'isolated-handdraw-e2e'))
    if owner is None:
        raise RuntimeError('isolated test account missing')
    role = db.scalar(select(models.Role).where(models.Role.role_key == 'member'))
    if not db.get(models.RolePermission, (role.id, 'images.use')):
        db.add(models.RolePermission(role_id=role.id, permission_code='images.use'))
    connection = models.ModelConnection(owner_user_id=owner.id, display_name='isolated mock', base_url='http://127.0.0.1:9/v1', credential_ciphertext=encrypt_secret('test'))
    db.add(connection)
    db.flush()
    db.add(models.ModelCatalogEntry(connection_id=connection.id, model_code='mock-image', display_name='isolated mock image', capabilities=['image.generate'], options={'supportedImageSizes': {'3:4': '768x1024'}, 'supportsEdits': False}))
    db.commit()
print('Isolated mock model and images.use configured.')
