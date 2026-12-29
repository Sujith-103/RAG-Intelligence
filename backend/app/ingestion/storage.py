"""Safe UUID-based local file storage with path traversal protection and orphan cleanup."""

from __future__ import annotations

import os
import re
import shutil
import time
import uuid
from pathlib import Path

from app.ingestion.errors import StorageError
from app.ingestion.models import SourceType, StoredFile

_ALLOWED_EXTENSIONS: frozenset[str] = frozenset({"pdf", "docx", "txt", "md"})
_SAFE_STORED_NAME_RE = re.compile(r"^[0-9a-f]{32}\.(pdf|docx|txt|md)$")


class LocalFileStorage:
    """Manages uploaded document files strictly confined under base_dir."""

    def __init__(self, base_dir: Path | str) -> None:
        self._base_dir = Path(base_dir).resolve()
        self._temp_dir = self._base_dir / "_tmp"

    @property
    def base_dir(self) -> Path:
        return self._base_dir

    @property
    def temp_dir(self) -> Path:
        return self._temp_dir

    def _safe_resolve(self, *parts: str) -> Path:
        candidate = (self._base_dir.joinpath(*parts)).resolve()
        if not candidate.is_relative_to(self._base_dir):
            raise StorageError("Resolved path escapes storage root directory.")
        return candidate

    def _validate_stored_filename(self, stored_filename: str) -> str:
        if (
            not stored_filename
            or "/" in stored_filename
            or "\\" in stored_filename
            or ".." in stored_filename
            or not _SAFE_STORED_NAME_RE.match(stored_filename)
        ):
            raise StorageError("Invalid stored filename format.")
        return stored_filename

    def generate_stored_filename(self, source_type: SourceType) -> str:
        if source_type not in _ALLOWED_EXTENSIONS:
            raise StorageError(f"Unsupported storage extension: {source_type}")
        return f"{uuid.uuid4().hex}.{source_type}"

    def save_from_temp(
        self,
        temp_path: Path,
        *,
        owner_id: uuid.UUID,
        kb_id: uuid.UUID,
        source_type: SourceType,
        content_hash: str,
        size_bytes: int,
    ) -> StoredFile:
        """Atomically move a validated temp file into a UUID-scoped storage path."""
        stored_filename = self.generate_stored_filename(source_type)
        kb_dir = self._safe_resolve(str(owner_id), str(kb_id))
        destination = self._safe_resolve(str(owner_id), str(kb_id), stored_filename)
        try:
            kb_dir.mkdir(parents=True, exist_ok=True)
            try:
                os.replace(temp_path, destination)
            except OSError:
                # Cross-filesystem fallback.
                shutil.move(str(temp_path), str(destination))
        except Exception as exc:
            temp_path.unlink(missing_ok=True)
            destination.unlink(missing_ok=True)
            raise StorageError("Failed to persist uploaded file safely.") from exc

        return StoredFile(
            owner_id=owner_id,
            kb_id=kb_id,
            stored_filename=stored_filename,
            relative_path=f"{owner_id}/{kb_id}/{stored_filename}",
            absolute_path=destination,
            source_type=source_type,
            size_bytes=size_bytes,
            content_hash=content_hash,
        )

    def resolve_path(
        self,
        owner_id: uuid.UUID,
        kb_id: uuid.UUID,
        stored_filename: str,
    ) -> Path:
        safe_name = self._validate_stored_filename(stored_filename)
        return self._safe_resolve(str(owner_id), str(kb_id), safe_name)

    def delete_file(
        self,
        owner_id: uuid.UUID,
        kb_id: uuid.UUID,
        stored_filename: str,
    ) -> bool:
        path = self.resolve_path(owner_id, kb_id, stored_filename)
        if not path.exists():
            return False
        path.unlink()
        self._prune_empty_dirs(owner_id, kb_id)
        return True

    def delete_kb_files(
        self,
        owner_id: uuid.UUID,
        kb_id: uuid.UUID,
        stored_filenames: list[str],
    ) -> int:
        """Delete files for a deleted knowledge base (matches KnowledgeBaseService callback)."""
        removed = 0
        for filename in stored_filenames:
            try:
                if self.delete_file(owner_id, kb_id, filename):
                    removed += 1
            except StorageError:
                continue
        self._prune_empty_dirs(owner_id, kb_id)
        return removed

    def find_and_remove_orphans(
        self,
        known_stored_filenames: set[str],
        *,
        min_age_seconds: int = 3600,
    ) -> list[str]:
        """Remove stored files absent from known_stored_filenames and older than min_age_seconds."""
        if not self._base_dir.exists():
            return []
        cutoff = time.time() - min_age_seconds
        removed: list[str] = []

        for path in self._base_dir.rglob("*"):
            if not path.is_file():
                continue
            if self._temp_dir in path.parents:
                # Also remove stale temp files abandoned during interrupted uploads.
                if path.stat().st_mtime <= cutoff:
                    path.unlink(missing_ok=True)
                    removed.append(str(path.relative_to(self._base_dir)))
                continue
            if path.name not in known_stored_filenames and path.stat().st_mtime <= cutoff:
                if not path.resolve().is_relative_to(self._base_dir):
                    continue
                path.unlink(missing_ok=True)
                removed.append(str(path.relative_to(self._base_dir)))

        return removed

    def _prune_empty_dirs(self, owner_id: uuid.UUID, kb_id: uuid.UUID) -> None:
        for directory in (
            self._safe_resolve(str(owner_id), str(kb_id)),
            self._safe_resolve(str(owner_id)),
        ):
            try:
                if directory.exists() and not any(directory.iterdir()):
                    directory.rmdir()
            except OSError:
                break
