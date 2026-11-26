import pytest
from app.services.image_service import ImageValidationError, storage_path


def test_storage_path_rejects_sibling_prefix_and_symlink_escape(tmp_path):
    root = tmp_path / 'images'
    root.mkdir()
    outside = tmp_path / 'images-private'
    outside.mkdir()
    assert storage_path(root, 'nested/a.png') == root / 'nested' / 'a.png'
    with pytest.raises(ImageValidationError):
        storage_path(root, '../images-private/secret.png')
    try:
        (root / 'link').symlink_to(outside, target_is_directory=True)
    except OSError:
        return
    with pytest.raises(ImageValidationError):
        storage_path(root, 'link/secret.png')
