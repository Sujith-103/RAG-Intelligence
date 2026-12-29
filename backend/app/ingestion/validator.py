"""Content-based file validation, streaming temp writes, and DOCX ZIP-bomb guards."""

from __future__ import annotations

import codecs
import hashlib
import os
import re
import tempfile
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import BinaryIO

from pypdf import PdfReader

from app.ingestion.errors import (
    FileTooLargeError,
    FileValidationError,
    UnsupportedFileTypeError,
)
from app.ingestion.models import SourceType, ValidatedUpload

ALLOWED_MIME_TYPES: dict[SourceType, str] = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain",
    "md": "text/markdown",
}

_BINARY_SIGNATURES: tuple[bytes, ...] = (
    b"%PDF-",
    b"PK\x03\x04",
    b"PK\x05\x06",
    b"PK\x07\x08",
    b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",  # OLE2 legacy DOC/XLS/PPT
    b"\x7fELF",
    b"MZ",
    b"\x89PNG\r\n\x1a\n",
    b"\xff\xd8\xff",
    b"GIF87a",
    b"GIF89a",
    b"\x1f\x8b",  # gzip
    b"RIFF",
    b"Rar!\x1a\x07",
)

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
_DOCX_REQUIRED_ENTRIES = frozenset({"[Content_Types].xml", "word/document.xml"})
_TEXT_CONTROL_BYTES = frozenset(range(0, 9)) | frozenset(range(14, 32)) | {127}
_DEFAULT_STREAM_CHUNK = 65_536


def sanitize_filename(raw_name: str | None, *, fallback: str = "document") -> str:
    """Strip directory paths, control chars, and unsafe characters from a display filename."""
    if not raw_name:
        return fallback
    # Strip both POSIX and Windows directory prefixes.
    basename = PureWindowsPath(raw_name.replace("\x00", "")).name
    basename = PurePosixPath(basename).name
    cleaned = _CONTROL_CHAR_RE.sub("", basename).strip().strip(".")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        return fallback
    if len(cleaned) <= 255:
        return cleaned
    stem, dot, ext = cleaned.rpartition(".")
    if dot and 1 <= len(ext) <= 12:
        max_stem = 255 - len(ext) - 1
        return f"{stem[:max_stem]}.{ext}"
    return cleaned[:255]


def stream_to_temp_file(
    stream: BinaryIO,
    *,
    temp_dir: Path,
    max_size_bytes: int,
    chunk_size: int = _DEFAULT_STREAM_CHUNK,
) -> tuple[Path, int, str]:
    """Stream upload bytes to a temp file, enforcing size limit and computing SHA-256."""
    temp_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix="upload_", suffix=".tmp", dir=str(temp_dir))
    temp_path = Path(tmp_name)
    hasher = hashlib.sha256()
    total_bytes = 0

    try:
        with os.fdopen(fd, "wb") as handle:
            while True:
                chunk = stream.read(chunk_size)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_size_bytes:
                    raise FileTooLargeError(
                        f"File exceeds the maximum allowed size of "
                        f"{max_size_bytes // (1024 * 1024)} MB."
                    )
                hasher.update(chunk)
                handle.write(chunk)
        if total_bytes == 0:
            raise FileValidationError("Uploaded file is empty.")
        return temp_path, total_bytes, hasher.hexdigest()
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise


def compute_sha256_streaming(path: Path, *, chunk_size: int = _DEFAULT_STREAM_CHUNK) -> str:
    """Compute SHA-256 hex digest without loading the full file into memory."""
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def _detect_extension(sanitized_name: str) -> str:
    return Path(sanitized_name).suffix.lower()


def _validate_pdf(path: Path) -> None:
    with path.open("rb") as handle:
        header = handle.read(1024)
    if b"%PDF-" not in header:
        raise UnsupportedFileTypeError("File content does not match a valid PDF header.")
    try:
        reader = PdfReader(str(path), strict=False)
        if reader.is_encrypted:
            raise FileValidationError("Encrypted PDF files are not supported.")
        _ = len(reader.pages)
    except FileValidationError:
        raise
    except Exception as exc:
        raise UnsupportedFileTypeError("File could not be parsed as a valid PDF.") from exc


def _validate_docx(
    path: Path,
    *,
    max_entries: int,
    max_uncompressed_bytes: int,
    max_compression_ratio: int,
) -> None:
    if not zipfile.is_zipfile(path):
        raise UnsupportedFileTypeError("File content does not match a valid DOCX archive.")

    try:
        with zipfile.ZipFile(path, "r") as archive:
            infos = archive.infolist()
            if len(infos) > max_entries:
                raise FileValidationError(
                    f"DOCX archive contains too many entries ({len(infos)} > {max_entries})."
                )

            total_uncompressed = 0
            total_compressed = 0
            names: set[str] = set()

            for info in infos:
                # Reject zip-slip traversal paths inside archive members.
                member = info.filename
                if (
                    member.startswith(("/", "\\"))
                    or ".." in PurePosixPath(member).parts
                    or ".." in PureWindowsPath(member).parts
                ):
                    raise FileValidationError("DOCX archive contains an unsafe entry path.")

                # Reject encrypted entries (flag bit 0).
                if info.flag_bits & 0x1:
                    raise FileValidationError("Encrypted DOCX archives are not supported.")

                uncompressed = max(0, info.file_size)
                compressed = max(0, info.compress_size)
                total_uncompressed += uncompressed
                total_compressed += compressed

                if total_uncompressed > max_uncompressed_bytes:
                    raise FileValidationError(
                        "DOCX uncompressed content exceeds the maximum allowed safety limit."
                    )
                if uncompressed > 1_048_576 and (
                    uncompressed / max(compressed, 1) > max_compression_ratio
                ):
                    raise FileValidationError(
                        "DOCX archive rejected due to suspicious compression ratio."
                    )
                names.add(member)

            if total_uncompressed > 1_048_576 and (
                total_uncompressed / max(total_compressed, 1) > max_compression_ratio
            ):
                raise FileValidationError(
                    "DOCX archive rejected due to suspicious overall compression ratio."
                )

            if not _DOCX_REQUIRED_ENTRIES.issubset(names):
                raise UnsupportedFileTypeError(
                    "Archive is not a valid DOCX document (missing required XML parts)."
                )
    except (FileValidationError, UnsupportedFileTypeError):
        raise
    except zipfile.BadZipFile as exc:
        raise UnsupportedFileTypeError("File is a corrupted or invalid DOCX archive.") from exc


def _validate_text_stream(path: Path, *, chunk_size: int = _DEFAULT_STREAM_CHUNK) -> None:
    decoder = codecs.getincrementaldecoder("utf-8")("strict")
    total_bytes = 0
    control_bytes = 0
    first_chunk = True

    with path.open("rb") as handle:
        while True:
            raw = handle.read(chunk_size)
            if not raw:
                break
            if first_chunk:
                first_chunk = False
                for sig in _BINARY_SIGNATURES:
                    if raw.startswith(sig):
                        raise UnsupportedFileTypeError(
                            "Binary file content cannot be uploaded as plain text or Markdown."
                        )
            if b"\x00" in raw:
                raise UnsupportedFileTypeError(
                    "File contains null bytes and cannot be treated as plain text or Markdown."
                )
            total_bytes += len(raw)
            control_bytes += sum(1 for byte in raw if byte in _TEXT_CONTROL_BYTES)
            try:
                decoder.decode(raw, final=False)
            except UnicodeDecodeError as exc:
                raise UnsupportedFileTypeError(
                    "Text and Markdown files must be valid UTF-8 encoded text."
                ) from exc

        try:
            decoder.decode(b"", final=True)
        except UnicodeDecodeError as exc:
            raise UnsupportedFileTypeError(
                "Text and Markdown files must be valid UTF-8 encoded text."
            ) from exc

    if total_bytes > 0 and (control_bytes / total_bytes) > 0.05:
        raise UnsupportedFileTypeError(
            "File contains too many control characters to be accepted as text."
        )


def validate_upload_file(
    path: Path,
    original_filename: str | None,
    *,
    max_size_bytes: int,
    max_docx_entries: int = 2000,
    max_docx_uncompressed_bytes: int = 100 * 1024 * 1024,
    max_docx_compression_ratio: int = 100,
    content_hash: str | None = None,
) -> ValidatedUpload:
    """Validate uploaded file content, size, and structure independently of client MIME type."""
    if not path.is_file():
        raise FileValidationError("Uploaded file could not be located for validation.")

    size_bytes = path.stat().st_size
    if size_bytes == 0:
        raise FileValidationError("Uploaded file is empty.")
    if size_bytes > max_size_bytes:
        raise FileTooLargeError(
            f"File exceeds the maximum allowed size of {max_size_bytes // (1024 * 1024)} MB."
        )

    sanitized_name = sanitize_filename(original_filename)
    ext = _detect_extension(sanitized_name)

    with path.open("rb") as handle:
        head = handle.read(1024)

    source_type: SourceType
    if ext == ".pdf" or b"%PDF-" in head:
        if ext and ext not in {".pdf"}:
            raise UnsupportedFileTypeError(
                "PDF file content does not match the provided file extension."
            )
        _validate_pdf(path)
        source_type = "pdf"
    elif ext == ".docx" or head.startswith(b"PK\x03\x04"):
        if ext and ext not in {".docx"}:
            raise UnsupportedFileTypeError(
                "Archive file content does not match the provided file extension."
            )
        _validate_docx(
            path,
            max_entries=max_entries_guard(max_docx_entries),
            max_uncompressed_bytes=max_docx_uncompressed_bytes,
            max_compression_ratio=max_docx_compression_ratio,
        )
        source_type = "docx"
    elif ext in {".txt", ".md", ".markdown", ""}:
        _validate_text_stream(path)
        source_type = "md" if ext in {".md", ".markdown"} else "txt"
    else:
        raise UnsupportedFileTypeError(
            f"Unsupported file extension '{ext}'. Allowed formats: PDF, DOCX, TXT, and Markdown."
        )

    digest = content_hash or compute_sha256_streaming(path)
    return ValidatedUpload(
        source_type=source_type,
        mime_type=ALLOWED_MIME_TYPES[source_type],
        sanitized_filename=sanitized_name,
        size_bytes=size_bytes,
        content_hash=digest,
    )


def max_entries_guard(value: int) -> int:
    return max(1, value)
