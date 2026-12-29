"""Framework-agnostic dataclasses passed between ingestion pipeline stages."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

SourceType = Literal["pdf", "docx", "txt", "md"]


@dataclass(frozen=True)
class ValidatedUpload:
    """Result of streaming content-level upload validation."""

    source_type: SourceType
    mime_type: str
    sanitized_filename: str
    size_bytes: int
    content_hash: str


@dataclass(frozen=True)
class StoredFile:
    """Metadata for a safely persisted upload file."""

    owner_id: uuid.UUID
    kb_id: uuid.UUID
    stored_filename: str
    relative_path: str
    absolute_path: Path
    source_type: SourceType
    size_bytes: int
    content_hash: str


@dataclass(frozen=True)
class ExtractedSection:
    """Logical section or page extracted from a document."""

    text: str
    page_number: int | None = None
    section_heading: str | None = None
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ExtractedDocument:
    """Complete extracted document preserving page numbers and source metadata."""

    source_type: SourceType
    original_filename: str
    sections: list[ExtractedSection]
    page_count: int | None = None
    metadata: dict[str, object] = field(default_factory=dict)

    @property
    def full_text(self) -> str:
        return "\n\n".join(section.text for section in self.sections if section.text)


@dataclass(frozen=True)
class TextChunk:
    """Deterministic text chunk ready for embedding and database persistence."""

    chunk_index: int
    content: str
    token_count: int
    page_number: int | None = None
    section_heading: str | None = None
    metadata: dict[str, object] = field(default_factory=dict)
