"""Format-specific text extractors preserving page numbers and section headings."""

from __future__ import annotations

import re
from pathlib import Path

from docx import Document as DocxDocument
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader

from app.ingestion.errors import ExtractionError, UnsupportedFileTypeError
from app.ingestion.models import ExtractedDocument, ExtractedSection, SourceType
from app.ingestion.normalizer import normalize_text

_ATX_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")


def extract_document(
    path: Path,
    *,
    source_type: SourceType,
    original_filename: str,
) -> ExtractedDocument:
    """Dispatch extraction by validated source type."""
    if source_type == "pdf":
        return extract_pdf(path, original_filename=original_filename)
    if source_type == "docx":
        return extract_docx(path, original_filename=original_filename)
    if source_type == "txt":
        return extract_txt(path, original_filename=original_filename)
    if source_type == "md":
        return extract_markdown(path, original_filename=original_filename)
    raise UnsupportedFileTypeError(f"Unsupported source type: {source_type}")


def extract_pdf(path: Path, *, original_filename: str) -> ExtractedDocument:
    """Extract PDF text page by page while preserving 1-indexed page numbers."""
    try:
        reader = PdfReader(str(path), strict=False)
        if reader.is_encrypted:
            raise ExtractionError("Encrypted PDF documents cannot be extracted.")

        sections: list[ExtractedSection] = []
        for idx, page in enumerate(reader.pages, start=1):
            raw_page = page.extract_text() or ""
            cleaned = normalize_text(raw_page)
            if cleaned:
                sections.append(
                    ExtractedSection(
                        text=cleaned,
                        page_number=idx,
                        section_heading=None,
                        metadata={"page_number": idx},
                    )
                )

        meta: dict[str, object] = {}
        if reader.metadata:
            if reader.metadata.title:
                meta["pdf_title"] = str(reader.metadata.title).strip()
            if reader.metadata.author:
                meta["pdf_author"] = str(reader.metadata.author).strip()

        page_count = len(reader.pages)
        return ExtractedDocument(
            source_type="pdf",
            original_filename=original_filename,
            sections=sections,
            page_count=page_count,
            metadata=meta,
        )
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError("Failed to extract text from PDF document.") from exc


def _iter_docx_blocks(doc: DocxDocument) -> list[Paragraph | Table]:  # type: ignore[valid-type]
    """Return paragraphs and tables in document reading order."""
    blocks: list[Paragraph | Table] = []
    for child in doc.element.body.iterchildren():
        if isinstance(child, CT_P):
            blocks.append(Paragraph(child, doc))
        elif isinstance(child, CT_Tbl):
            blocks.append(Table(child, doc))
    return blocks


def extract_docx(path: Path, *, original_filename: str) -> ExtractedDocument:
    """Extract DOCX paragraphs and tables while tracking Heading styles."""
    try:
        doc = DocxDocument(str(path))
        sections: list[ExtractedSection] = []
        current_heading: str | None = None
        buffer: list[str] = []

        def flush() -> None:
            if not buffer:
                return
            cleaned = normalize_text("\n\n".join(buffer))
            buffer.clear()
            if cleaned:
                sections.append(
                    ExtractedSection(
                        text=cleaned,
                        page_number=None,
                        section_heading=current_heading,
                        metadata={},
                    )
                )

        for block in _iter_docx_blocks(doc):
            if isinstance(block, Paragraph):
                text = normalize_text(block.text)
                if not text:
                    continue
                style_name = (block.style.name if block.style else "") or ""
                is_heading = style_name.lower().startswith("heading") or (
                    style_name.lower() == "title"
                )
                if is_heading:
                    flush()
                    current_heading = text[:500]
                else:
                    buffer.append(text)
            else:
                table_lines: list[str] = []
                for row in block.rows:
                    cells = [normalize_text(cell.text).replace("\n", " ") for cell in row.cells]
                    if any(cells):
                        table_lines.append(" | ".join(cells))
                if table_lines:
                    buffer.append("\n".join(table_lines))

        flush()

        meta: dict[str, object] = {}
        props = doc.core_properties
        if props.title:
            meta["doc_title"] = str(props.title).strip()
        if props.author:
            meta["doc_author"] = str(props.author).strip()

        return ExtractedDocument(
            source_type="docx",
            original_filename=original_filename,
            sections=sections,
            page_count=None,
            metadata=meta,
        )
    except Exception as exc:
        raise ExtractionError("Failed to extract text from DOCX document.") from exc


def extract_txt(path: Path, *, original_filename: str) -> ExtractedDocument:
    """Extract normalized text from a UTF-8 plain text file."""
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except Exception as exc:
        raise ExtractionError("Failed to read UTF-8 plain text file.") from exc

    cleaned = normalize_text(raw)
    sections = [ExtractedSection(text=cleaned)] if cleaned else []
    return ExtractedDocument(
        source_type="txt",
        original_filename=original_filename,
        sections=sections,
        page_count=None,
        metadata={},
    )


def extract_markdown(path: Path, *, original_filename: str) -> ExtractedDocument:
    """Extract Markdown sections keyed by ATX headings while ignoring fenced code blocks."""
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except Exception as exc:
        raise ExtractionError("Failed to read UTF-8 Markdown file.") from exc

    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    sections: list[ExtractedSection] = []
    current_heading: str | None = None
    buffer: list[str] = []
    in_fence = False
    fence_char = ""

    def flush() -> None:
        if not buffer:
            return
        cleaned = normalize_text("\n".join(buffer))
        buffer.clear()
        if cleaned:
            sections.append(
                ExtractedSection(
                    text=cleaned,
                    page_number=None,
                    section_heading=current_heading,
                    metadata={},
                )
            )

    for line in raw.split("\n"):
        fence_match = _FENCE_RE.match(line)
        if fence_match:
            marker = fence_match.group(1)[0]
            if not in_fence:
                in_fence = True
                fence_char = marker
            elif marker == fence_char:
                in_fence = False
                fence_char = ""
            buffer.append(line)
            continue

        if not in_fence:
            heading_match = _ATX_HEADING_RE.match(line)
            if heading_match:
                flush()
                current_heading = normalize_text(heading_match.group(2))[:500] or None
                continue

        buffer.append(line)

    flush()
    return ExtractedDocument(
        source_type="md",
        original_filename=original_filename,
        sections=sections,
        page_count=None,
        metadata={},
    )
