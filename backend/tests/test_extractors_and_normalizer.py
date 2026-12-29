"""Unit tests for text normalization and PDF/DOCX/TXT/Markdown extractors."""

from __future__ import annotations

from pathlib import Path

from app.ingestion.extractors import extract_document
from app.ingestion.normalizer import normalize_text
from docx import Document as DocxDocument
from tests.test_file_validator import _make_minimal_pdf


def test_normalize_text_cleans_whitespace_and_control_chars() -> None:
    raw = "\ufeffHello\u00a0\u00a0world!\r\n\r\n\r\nLine\x00two\u200b\twith  spaces.\r"
    normalized = normalize_text(raw)
    assert normalized == "Hello world!\n\nLinetwo with spaces."


def test_extract_pdf_preserves_page_numbers(tmp_path: Path) -> None:
    pdf_path = tmp_path / "multi.pdf"
    pdf_path.write_bytes(_make_minimal_pdf(["First page alpha", "Second page beta"]))

    doc = extract_document(pdf_path, source_type="pdf", original_filename="multi.pdf")
    assert doc.source_type == "pdf"
    assert doc.page_count == 2
    assert len(doc.sections) == 2
    assert doc.sections[0].page_number == 1
    assert "First page alpha" in doc.sections[0].text
    assert doc.sections[1].page_number == 2
    assert "Second page beta" in doc.sections[1].text


def test_extract_docx_preserves_headings_and_tables(tmp_path: Path) -> None:
    path = tmp_path / "report.docx"
    docx = DocxDocument()
    docx.core_properties.title = "Quarterly Summary"
    docx.core_properties.author = "Alice"
    docx.add_heading("Introduction", level=1)
    docx.add_paragraph("Overview text.")
    table = docx.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Metric"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Recall"
    table.cell(1, 1).text = "0.92"
    docx.add_heading("Conclusion", level=1)
    docx.add_paragraph("Final thoughts.")
    docx.save(str(path))

    doc = extract_document(path, source_type="docx", original_filename="report.docx")
    assert doc.metadata["doc_title"] == "Quarterly Summary"
    assert doc.metadata["doc_author"] == "Alice"
    assert len(doc.sections) == 2
    assert doc.sections[0].section_heading == "Introduction"
    assert "Metric | Value" in doc.sections[0].text
    assert "Recall | 0.92" in doc.sections[0].text
    assert doc.sections[1].section_heading == "Conclusion"


def test_extract_markdown_ignores_headings_inside_code_fences(tmp_path: Path) -> None:
    md_path = tmp_path / "guide.md"
    md_path.write_text(
        "# Setup\n\nInstall steps:\n\n```python\n"
        "# Not a heading\nx = 1\n```\n\n## Usage\n\nRun it.\n",
        encoding="utf-8",
    )
    doc = extract_document(md_path, source_type="md", original_filename="guide.md")
    assert len(doc.sections) == 2
    assert doc.sections[0].section_heading == "Setup"
    assert "# Not a heading" in doc.sections[0].text
    assert doc.sections[1].section_heading == "Usage"
    assert "Run it." in doc.sections[1].text


def test_extract_txt(tmp_path: Path) -> None:
    txt_path = tmp_path / "notes.txt"
    txt_path.write_text("Line one.\r\n\r\nLine two.", encoding="utf-8")
    doc = extract_document(txt_path, source_type="txt", original_filename="notes.txt")
    assert doc.source_type == "txt"
    assert len(doc.sections) == 1
    assert doc.sections[0].text == "Line one.\n\nLine two."
