"""Unit tests for UUID-based LocalFileStorage, path traversal guards, and orphan cleanup."""

from __future__ import annotations

import os
import time
import uuid
from pathlib import Path

import pytest
from app.ingestion.errors import StorageError
from app.ingestion.storage import LocalFileStorage


def test_save_resolve_and_delete_file(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path / "uploads")
    owner_id = uuid.uuid4()
    kb_id = uuid.uuid4()

    temp = storage.temp_dir / "upload_test.tmp"
    temp.parent.mkdir(parents=True, exist_ok=True)
    temp.write_text("hello storage", encoding="utf-8")

    stored = storage.save_from_temp(
        temp,
        owner_id=owner_id,
        kb_id=kb_id,
        source_type="txt",
        content_hash="a" * 64,
        size_bytes=13,
    )
    assert not temp.exists()
    assert stored.absolute_path.exists()
    assert stored.stored_filename.endswith(".txt")
    assert stored.absolute_path.resolve().is_relative_to(storage.base_dir)
    assert storage.resolve_path(owner_id, kb_id, stored.stored_filename) == stored.absolute_path

    # Cleanup removes file and prunes empty KB + owner folders.
    removed_count = storage.delete_kb_files(owner_id, kb_id, [stored.stored_filename])
    assert removed_count == 1
    assert not stored.absolute_path.exists()
    assert not (storage.base_dir / str(owner_id) / str(kb_id)).exists()
    assert not (storage.base_dir / str(owner_id)).exists()


def test_rejects_path_traversal_stored_filenames(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path / "uploads")
    owner_id = uuid.uuid4()
    kb_id = uuid.uuid4()

    for bad_name in ("../../secret.txt", "..\\secret.txt", "sub/file.pdf", "not-a-uuid.txt"):
        with pytest.raises(StorageError):
            storage.resolve_path(owner_id, kb_id, bad_name)
        with pytest.raises(StorageError):
            storage.delete_file(owner_id, kb_id, bad_name)


def test_find_and_remove_orphans_respects_age_and_known_set(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path / "uploads")
    owner_id = uuid.uuid4()
    kb_id = uuid.uuid4()
    folder = storage.base_dir / str(owner_id) / str(kb_id)
    folder.mkdir(parents=True, exist_ok=True)

    known_name = f"{uuid.uuid4().hex}.txt"
    orphan_old_name = f"{uuid.uuid4().hex}.txt"
    orphan_new_name = f"{uuid.uuid4().hex}.txt"

    known = folder / known_name
    orphan_old = folder / orphan_old_name
    orphan_new = folder / orphan_new_name

    known.write_text("keep", encoding="utf-8")
    orphan_old.write_text("remove", encoding="utf-8")
    orphan_new.write_text("too fresh", encoding="utf-8")

    # Backdate known and old orphan to > 2 hours ago.
    old_time = time.time() - 7200
    os.utime(known, (old_time, old_time))
    os.utime(orphan_old, (old_time, old_time))

    removed = storage.find_and_remove_orphans({known_name}, min_age_seconds=3600)
    assert len(removed) == 1
    assert orphan_old_name in removed[0]
    assert known.exists()
    assert not orphan_old.exists()
    assert orphan_new.exists()
