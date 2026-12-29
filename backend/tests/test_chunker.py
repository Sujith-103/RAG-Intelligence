"""Unit tests for deterministic paragraph/sentence chunking and metadata preservation."""

from __future__ import annotations

import pytest
from app.ingestion.chunker import chunk_document
from app.ingestion.models import ExtractedDocument, ExtractedSection


def test_chunking_is_deterministic_and_preserves_metadata() -> None:
    doc = ExtractedDocument(
        source_type="pdf",
        original_filename="manual.pdf",
        page_count=2,
        sections=[
            ExtractedSection(
                text=(
                    "First sentence on page one. Second sentence adds detail. "
                    "Third sentence explains retrieval architecture.\n\n"
                    "Second paragraph discusses hybrid ranking and citations."
                ),
                page_number=1,
                section_heading="Overview",
            ),
            ExtractedSection(
                text="Page two contains evaluation metrics such as precision and recall.",
                page_number=2,
                section_heading="Evaluation",
            ),
        ],
    )

    first = chunk_document(doc, chunk_size=90, chunk_overlap=25)
    second = chunk_document(doc, chunk_size=90, chunk_overlap=25)

    assert first == second
    assert len(first) >= 3
    assert [c.chunk_index for c in first] == list(range(len(first)))
    assert all(c.token_count >= 1 for c in first)
    assert all(len(c.content) <= 90 for c in first)
    assert first[0].page_number == 1
    assert first[0].section_heading == "Overview"
    assert first[0].metadata["source_filename"] == "manual.pdf"
    assert first[-1].page_number == 2
    assert first[-1].section_heading == "Evaluation"


def test_chunking_handles_unbroken_long_string_and_invalid_params() -> None:
    doc = ExtractedDocument(
        source_type="txt",
        original_filename="long.txt",
        sections=[ExtractedSection(text="X" * 250)],
    )
    chunks = chunk_document(doc, chunk_size=100, chunk_overlap=20)
    assert len(chunks) == 3
    assert all(len(c.content) <= 100 for c in chunks)

    with pytest.raises(ValueError, match="positive"):
        chunk_document(doc, chunk_size=0, chunk_overlap=0)
    with pytest.raises(ValueError, match="chunk_overlap"):
        chunk_document(doc, chunk_size=100, chunk_overlap=100)
