"""Unit tests for content-based file validation, ZIP-bomb guards, and streaming writes."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from app.ingestion.errors import (
    FileTooLargeError,
    FileValidationError,
    UnsupportedFileTypeError,
)
from app.ingestion.validator import (
    sanitize_filename,
    stream_to_temp_file,
    validate_upload_file,
)
from docx import Document as DocxDocument


def _make_minimal_pdf(pages: list[str] | None = None) -> bytes:
    """Build a valid minimal PDF with Helvetica text streams and valid xref table."""
    page_texts = pages or ["Hello PDF"]
    objects: list[bytes] = []

    # 1: Catalog, 2: Pages, 3: Font
    page_obj_nums: list[int] = []
    next_id = 4
    page_entries: list[tuple[int, int, str]] = []
    for text in page_texts:
        page_id = next_id
        content_id = next_id + 1
        next_id += 2
        page_obj_nums.append(page_id)
        page_entries.append((page_id, content_id, text))

    kids = " ".join(f"{pid} 0 R" for pid in page_obj_nums)
    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    objects.append(
        f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {len(page_obj_nums)} >>\nendobj\n".encode()
    )
    objects.append(
        b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    )

    for page_id, content_id, text in page_entries:
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream_data = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
        objects.append(
            (
                f"{page_id} 0 obj\n"
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>\n"
                f"endobj\n"
            ).encode()
        )
        objects.append(
            
                f"{content_id} 0 obj\n<< /Length {len(stream_data)} >>\nstream\n".encode()
                + stream_data
                + b"\nendstream\nendobj\n"
            
        )

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode())
    out.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        out.extend(f"{offset:010d} 00000 n \n".encode())
    out.extend(
        (
            f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode()
    )
    return bytes(out)


def _make_valid_docx(path: Path) -> Path:
    doc = DocxDocument()
    doc.add_heading("Architecture Overview", level=1)
    doc.add_paragraph("This is a valid DOCX file for testing.")
    doc.save(str(path))
    return path


def test_sanitize_filename_strips_traversal_and_control_chars() -> None:
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename(r"C:\Windows\System32\cmd.exe") == "cmd.exe"
    assert sanitize_filename("my\x00file\nname.pdf") == "myfilename.pdf"
    assert sanitize_filename("...") == "document"
    assert sanitize_filename(None) == "document"
    long_name = "a" * 300 + ".pdf"
    result = sanitize_filename(long_name)
    assert len(result) == 255
    assert result.endswith(".pdf")


def test_stream_to_temp_file_enforces_limit_and_cleans_up(tmp_path: Path) -> None:
    payload = b"x" * 2048
    with pytest.raises(FileTooLargeError):
        stream_to_temp_file(
            io.BytesIO(payload),
            temp_dir=tmp_path,
            max_size_bytes=1024,
            chunk_size=256,
        )
    # Temp file must be deleted on error.
    assert list(tmp_path.iterdir()) == []

    # Empty stream must fail and clean up.
    with pytest.raises(FileValidationError, match="empty"):
        stream_to_temp_file(io.BytesIO(b""), temp_dir=tmp_path, max_size_bytes=1024)
    assert list(tmp_path.iterdir()) == []


def test_validate_valid_files(tmp_path: Path) -> None:
    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(_make_minimal_pdf(["Hello Page 1"]))
    res_pdf = validate_upload_file(pdf_path, "sample.pdf", max_size_bytes=1024 * 1024)
    assert res_pdf.source_type == "pdf"
    assert res_pdf.mime_type == "application/pdf"

    docx_path = _make_valid_docx(tmp_path / "sample.docx")
    res_docx = validate_upload_file(docx_path, "sample.docx", max_size_bytes=1024 * 1024)
    assert res_docx.source_type == "docx"

    txt_path = tmp_path / "notes.txt"
    txt_path.write_text("Plain UTF-8 notes.", encoding="utf-8")
    res_txt = validate_upload_file(txt_path, "notes.txt", max_size_bytes=1024 * 1024)
    assert res_txt.source_type == "txt"

    md_path = tmp_path / "guide.md"
    md_path.write_text("# Guide\n\nMarkdown content.", encoding="utf-8")
    res_md = validate_upload_file(md_path, "guide.md", max_size_bytes=1024 * 1024)
    assert res_md.source_type == "md"


def test_rejects_spoofed_and_malicious_files(tmp_path: Path) -> None:
    # Text masquerading as PDF
    fake_pdf = tmp_path / "fake.pdf"
    fake_pdf.write_text("Not actually a PDF", encoding="utf-8")
    with pytest.raises(UnsupportedFileTypeError):
        validate_upload_file(fake_pdf, "fake.pdf", max_size_bytes=1024 * 1024)

    # PDF bytes masquerading as TXT
    pdf_as_txt = tmp_path / "disguised.txt"
    pdf_as_txt.write_bytes(_make_minimal_pdf(["sneaky"]))
    with pytest.raises(UnsupportedFileTypeError):
        validate_upload_file(pdf_as_txt, "disguised.txt", max_size_bytes=1024 * 1024)

    # PNG binary masquerading as Markdown
    png_as_md = tmp_path / "image.md"
    png_as_md.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    with pytest.raises(UnsupportedFileTypeError):
        validate_upload_file(png_as_md, "image.md", max_size_bytes=1024 * 1024)

    # Plain ZIP missing DOCX XML parts
    plain_zip = tmp_path / "not_docx.docx"
    with zipfile.ZipFile(plain_zip, "w") as zf:
        zf.writestr("hello.txt", "just a zip")
    with pytest.raises(UnsupportedFileTypeError, match="missing required XML"):
        validate_upload_file(plain_zip, "not_docx.docx", max_size_bytes=1024 * 1024)

    # Invalid UTF-8 in TXT
    bad_utf8 = tmp_path / "bad.txt"
    bad_utf8.write_bytes(b"\xff\xfe\xfd")
    with pytest.raises(UnsupportedFileTypeError, match="UTF-8"):
        validate_upload_file(bad_utf8, "bad.txt", max_size_bytes=1024 * 1024)

    # Unsupported extension
    exe_file = tmp_path / "malware.exe"
    exe_file.write_text("harmless", encoding="utf-8")
    with pytest.raises(UnsupportedFileTypeError, match="Unsupported file extension"):
        validate_upload_file(exe_file, "malware.exe", max_size_bytes=1024 * 1024)


def test_docx_zip_bomb_and_zip_slip_guards(tmp_path: Path) -> None:
    # Zip-slip member path
    slip = tmp_path / "slip.docx"
    with zipfile.ZipFile(slip, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "<doc/>")
        zf.writestr("../escape.txt", "boom")
    with pytest.raises(FileValidationError, match="unsafe entry path"):
        validate_upload_file(slip, "slip.docx", max_size_bytes=10 * 1024 * 1024)

    # High compression ratio ZIP bomb (>1 MB uncompressed, tiny compressed)
    bomb = tmp_path / "bomb.docx"
    with zipfile.ZipFile(bomb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "A" * (3 * 1024 * 1024))
    with pytest.raises(FileValidationError, match="compression ratio"):
        validate_upload_file(
            bomb,
            "bomb.docx",
            max_size_bytes=10 * 1024 * 1024,
            max_docx_compression_ratio=50,
        )

    # Too many entries
    many = tmp_path / "many.docx"
    with zipfile.ZipFile(many, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "<doc/>")
        for i in range(15):
            zf.writestr(f"word/extra_{i}.xml", "<x/>")
    with pytest.raises(FileValidationError, match="too many entries"):
        validate_upload_file(
            many,
            "many.docx",
            max_size_bytes=10 * 1024 * 1024,
            max_docx_entries=10,
        )
