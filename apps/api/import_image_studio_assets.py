"""Copy a local, user-authorized reference asset pack without overwriting data.

Usage: python import_image_studio_assets.py /path/to/reference-project /path/to/new-pack
The target must not exist. No network access is performed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile


def import_pack(source: Path, destination: Path) -> dict:
    source = source.resolve(strict=True)
    destination = destination.absolute()
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"Destination already exists: {destination}")
    if not destination.parent.is_dir():
        raise FileNotFoundError(f"Destination parent does not exist: {destination.parent}")
    # A destination inside the source would make enumeration recursive and corrupt the inventory.
    if destination.resolve().is_relative_to(source):
        raise ValueError("Destination must not be inside source")
    for required in ("gallery/LICENSE", "assets/handraw-LICENSE.txt", "NOTICE.md"):
        if (source / required).is_symlink():
            raise ValueError(f"Source symlink is not allowed: {source / required}")
        if not (source / required).is_file():
            raise FileNotFoundError(f"Required provenance file missing: {required}")
    inputs = []
    for root_name in ("assets", "gallery"):
        root = source / root_name
        if root.is_symlink() or not root.is_dir():
            raise ValueError(f"Source directory missing or symlinked: {root_name}")
        for directory, dirs, files in os.walk(root, followlinks=False):
            folder = Path(directory)
            for name in dirs + files:
                if (folder / name).is_symlink():
                    raise ValueError(f"Source symlink is not allowed: {folder / name}")
            inputs.extend(folder / name for name in files)
    inputs.append(source / "NOTICE.md")
    staging = Path(tempfile.mkdtemp(prefix=f".{destination.name}-", dir=destination.parent))
    try:
        records = []
        for file in sorted(inputs):
            relative = file.relative_to(source)
            target = staging / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            size = 0
            with file.open("rb") as reader, target.open("xb") as writer:
                while chunk := reader.read(1024 * 1024):
                    digest.update(chunk)
                    size += len(chunk)
                    writer.write(chunk)
            records.append({"path": relative.as_posix(), "bytes": size, "sha256": digest.hexdigest()})
        manifest = {
            "format": 1,
            "source": "local dsh-handraw-style reference package",
            "authorization": "User stated on 2026-11-25 that all materials are authorized for copying; independent evidence was not provided.",
            "licenseNotice": "Preserved original notices apply; gallery/LICENSE states a non-commercial restriction. User authorization is a separate assertion, not a replacement license.",
            "attribution": "handraw-style by yang0, https://github.com/yang0/handraw-style; gallery attribution in NOTICE.md and gallery/LICENSE.",
            "files": records,
        }
        (staging / "MANIFEST.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        # rename() fails rather than merging an existing non-empty directory on supported hosts.
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(f"Destination appeared during import: {destination}")
        staging.rename(destination)
        return {"files": len(records), "bytes": sum(row["bytes"] for row in records)}
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(json.dumps(import_pack(args.source, args.destination), ensure_ascii=False))


if __name__ == "__main__":
    main()
