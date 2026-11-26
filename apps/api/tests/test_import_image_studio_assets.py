import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("import_image_studio_assets", Path(__file__).resolve().parents[1] / "import_image_studio_assets.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "source"
    for name, content in {"gallery/LICENSE": b"gallery license", "assets/handraw-LICENSE.txt": b"handraw license", "NOTICE.md": b"attribution", "gallery/img/image.webp": b"image"}.items():
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
    return root


def test_import_preserves_files_and_hashes(source, tmp_path):
    dest = tmp_path / "pack"
    result = module.import_pack(source, dest)
    manifest = json.loads((dest / "MANIFEST.json").read_text(encoding="utf-8"))
    assert result["files"] == len(manifest["files"]) == 4
    assert "non-commercial" in manifest["licenseNotice"]
    assert "independent evidence was not provided" in manifest["authorization"]
    for row in manifest["files"]:
        data = (dest / row["path"]).read_bytes()
        assert data == (source / row["path"]).read_bytes()
        assert len(data) == row["bytes"]
        assert hashlib.sha256(data).hexdigest() == row["sha256"]


def test_existing_destination_is_untouched(source, tmp_path):
    dest = tmp_path / "pack"
    dest.mkdir()
    (dest / "existing").write_text("keep")
    with pytest.raises(FileExistsError):
        module.import_pack(source, dest)
    assert (dest / "existing").read_text() == "keep"


def test_destination_inside_source_rejected(source):
    with pytest.raises(ValueError, match="inside source"):
        module.import_pack(source, source / "pack")


def test_missing_provenance_rejected(source, tmp_path):
    (source / "NOTICE.md").unlink()
    with pytest.raises(FileNotFoundError, match="provenance"):
        module.import_pack(source, tmp_path / "pack")


@pytest.mark.parametrize("name", ["NOTICE.md", "gallery/img/image.webp"])
def test_symlink_rejected(source, tmp_path, name):
    path = source / name
    path.unlink()
    try:
        path.symlink_to(source / "gallery/LICENSE")
    except OSError:
        pytest.skip("symlink creation unavailable")
    with pytest.raises(ValueError, match="symlink"):
        module.import_pack(source, tmp_path / "pack")
