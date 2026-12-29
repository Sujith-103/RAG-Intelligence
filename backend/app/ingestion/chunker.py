"""Deterministic paragraph- and sentence-aware text chunker with configurable overlap."""

from __future__ import annotations

import re

from app.ingestion.models import ExtractedDocument, TextChunk

_PARAGRAPH_SPLIT_RE = re.compile(r"\n{2,}")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def estimate_token_count(text: str) -> int:
    """Fast, deterministic token estimate (~4 chars/token) without tokenizer overhead."""
    cleaned = text.strip()
    if not cleaned:
        return 0
    return max(1, (len(cleaned) + 3) // 4)


def _split_long_unit(text: str, max_chars: int) -> list[str]:
    """Split an oversized paragraph into sentence, line, word, or hard slices."""
    if len(text) <= max_chars:
        return [text]

    # Try sentence boundaries first.
    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(text) if s.strip()]
    if len(sentences) > 1:
        units: list[str] = []
        current = ""
        for sent in sentences:
            if len(sent) > max_chars:
                if current:
                    units.append(current)
                    current = ""
                units.extend(_split_by_words(sent, max_chars))
            elif not current:
                current = sent
            elif len(current) + 1 + len(sent) <= max_chars:
                current = f"{current} {sent}"
            else:
                units.append(current)
                current = sent
        if current:
            units.append(current)
        return units

    return _split_by_words(text, max_chars)


def _split_by_words(text: str, max_chars: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    parts: list[str] = []
    current = ""
    for word in words:
        if len(word) > max_chars:
            if current:
                parts.append(current)
                current = ""
            for start in range(0, len(word), max_chars):
                parts.append(word[start : start + max_chars])
        elif not current:
            current = word
        elif len(current) + 1 + len(word) <= max_chars:
            current = f"{current} {word}"
        else:
            parts.append(current)
            current = word
    if current:
        parts.append(current)
    return parts


def _overlap_tail(text: str, overlap_chars: int) -> str:
    """Return a clean trailing overlap snippet trimmed at a word boundary."""
    if overlap_chars <= 0 or not text:
        return ""
    if len(text) <= overlap_chars:
        return text
    snippet = text[-overlap_chars:]
    # Trim partial leading word when whitespace exists.
    space_idx = snippet.find(" ")
    if 0 < space_idx < len(snippet) - 1:
        snippet = snippet[space_idx + 1 :]
    return snippet.strip()


def chunk_document(
    document: ExtractedDocument,
    *,
    chunk_size: int = 1200,
    chunk_overlap: int = 200,
) -> list[TextChunk]:
    """Split an ExtractedDocument into deterministic overlapping chunks with metadata."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be a positive integer.")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must satisfy 0 <= chunk_overlap < chunk_size.")

    chunks: list[TextChunk] = []
    chunk_index = 0

    for section_idx, section in enumerate(document.sections):
        section_text = section.text.strip()
        if not section_text:
            continue

        paragraphs = [p.strip() for p in _PARAGRAPH_SPLIT_RE.split(section_text) if p.strip()]
        units: list[str] = []
        for para in paragraphs:
            units.extend(_split_long_unit(para, chunk_size))

        raw_chunks: list[str] = []
        current = ""
        for unit in units:
            if not current:
                current = unit
            elif len(current) + 2 + len(unit) <= chunk_size:
                current = f"{current}\n\n{unit}"
            else:
                raw_chunks.append(current)
                tail = _overlap_tail(current, chunk_overlap)
                if tail and len(tail) + 2 + len(unit) <= chunk_size:
                    current = f"{tail}\n\n{unit}"
                else:
                    current = unit
        if current:
            raw_chunks.append(current)

        cursor = 0
        for part in raw_chunks:
            # Locate best-effort character offset within section for provenance.
            anchor = section_text.find(part[:40], cursor)
            if anchor == -1:
                anchor = section_text.find(part[:40])
            char_start = anchor if anchor != -1 else cursor
            char_end = min(len(section_text), char_start + len(part))
            if anchor != -1:
                cursor = max(cursor, char_start + 1)

            metadata: dict[str, object] = {
                "source_filename": document.original_filename,
                "source_type": document.source_type,
                "section_index": section_idx,
                "char_start": char_start,
                "char_end": char_end,
                "chunk_size": chunk_size,
                "chunk_overlap": chunk_overlap,
            }
            if section.page_number is not None:
                metadata["page_number"] = section.page_number
            if section.section_heading:
                metadata["section_heading"] = section.section_heading
            metadata.update(section.metadata)

            chunks.append(
                TextChunk(
                    chunk_index=chunk_index,
                    content=part,
                    token_count=estimate_token_count(part),
                    page_number=section.page_number,
                    section_heading=section.section_heading,
                    metadata=metadata,
                )
            )
            chunk_index += 1

    return chunks
