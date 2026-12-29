"""Domain exceptions raised by the document ingestion pipeline."""

from __future__ import annotations


class IngestionError(Exception):
    """Base error for document validation, storage, extraction, and chunking."""


class FileValidationError(IngestionError):
    """Raised when an uploaded file fails safety or content validation."""


class UnsupportedFileTypeError(FileValidationError):
    """Raised when detected file content does not match PDF, DOCX, TXT, or Markdown."""


class FileTooLargeError(FileValidationError):
    """Raised when upload bytes exceed the configured size limit."""


class ExtractionError(IngestionError):
    """Raised when text cannot be extracted from a validated file."""


class StorageError(IngestionError):
    """Raised when local storage operations fail or violate path safety."""
