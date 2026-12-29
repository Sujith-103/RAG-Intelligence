"""Bounded, deduplicated, prompt-injection-hardened RAG context builder."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from app.schemas.retrieval import RetrievalChunkResult

# Neutralize XML-like delimiter tags inside untrusted document chunks so they cannot
# escape <retrieved_context> or spoof trusted <system> boundaries.
_DELIMITER_ESCAPE_RE = re.compile(
    r"<\s*/?\s*(retrieved_context|conversation_summary|existing_summary|"
    r"transcript|document|source|system|assistant|user)\b[^>]*>",
    re.IGNORECASE,
)


def sanitize_untrusted_text(text: str) -> str:
    """Escape delimiter-spoofing tags in retrieved document text."""
    return _DELIMITER_ESCAPE_RE.sub(lambda m: f"[{m.group(0)[1:-1].strip()}]", text)


def build_excerpt(text: str, *, max_chars: int = 320) -> str:
    """Create a clean, bounded supporting excerpt directly from chunk text."""
    collapsed = " ".join(text.split())
    if len(collapsed) <= max_chars:
        return collapsed
    cutoff = collapsed[:max_chars].rsplit(" ", 1)[0]
    snippet = cutoff if cutoff and len(cutoff) >= max_chars // 2 else collapsed[:max_chars]
    return f"{snippet.rstrip()}..."


@dataclass(frozen=True)
class ContextSource:
    """Ground-truth source record bound to a 1-indexed citation marker [citation_index]."""

    citation_index: int
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    source_filename: str
    page_number: int | None
    section_heading: str | None
    excerpt: str
    score: float
    retrieval_method: str


@dataclass(frozen=True)
class BuiltContext:
    """Formatted prompt context paired with its verified source lookup list."""

    formatted_context: str
    sources: list[ContextSource]
    total_chars: int
    truncated_chunks: int


def build_rag_context(
    chunks: list[RetrievalChunkResult],
    *,
    max_context_chars: int = 12000,
    max_chunks: int = 6,
    max_excerpt_chars: int = 320,
) -> BuiltContext:
    """Deduplicate, sanitize, and budget retrieved chunks into numbered <source> blocks."""
    if max_context_chars <= 0 or max_chunks <= 0:
        return BuiltContext(formatted_context="", sources=[], total_chars=0, truncated_chunks=0)

    seen_chunk_ids: set[uuid.UUID] = set()
    sources: list[ContextSource] = []
    blocks: list[str] = []
    total_chars = 0
    truncated_chunks = 0

    for chunk in chunks:
        if chunk.chunk_id in seen_chunk_ids:
            continue
        seen_chunk_ids.add(chunk.chunk_id)

        if len(sources) >= max_chunks:
            truncated_chunks += 1
            continue

        citation_idx = len(sources) + 1
        safe_file = sanitize_untrusted_text(chunk.source_filename)
        meta_parts = [f'id="{citation_idx}"', f'file="{safe_file}"']
        if chunk.page_number is not None:
            meta_parts.append(f'page="{chunk.page_number}"')
        if chunk.section_heading:
            meta_parts.append(f'section="{sanitize_untrusted_text(chunk.section_heading)}"')

        safe_content = sanitize_untrusted_text(chunk.content.strip())
        header = f"<source {' '.join(meta_parts)}>"
        footer = "</source>"
        block = f"{header}\n{safe_content}\n{footer}"
        added_len = len(block) + (2 if blocks else 0)

        if total_chars + added_len > max_context_chars:
            # Never split mid-tag or exceed budget silently; track skipped chunks.
            remaining = max_context_chars - total_chars - (2 if blocks else 0)
            overhead = len(header) + len(footer) + 2
            if not blocks and remaining > overhead + 40:
                clipped = safe_content[: remaining - overhead - 3].rstrip() + "..."
                block = f"{header}\n{clipped}\n{footer}"
                blocks.append(block)
                total_chars += len(block)
                sources.append(
                    ContextSource(
                        citation_index=citation_idx,
                        chunk_id=chunk.chunk_id,
                        document_id=chunk.document_id,
                        source_filename=chunk.source_filename,
                        page_number=chunk.page_number,
                        section_heading=chunk.section_heading,
                        excerpt=build_excerpt(clipped, max_chars=max_excerpt_chars),
                        score=chunk.score,
                        retrieval_method=chunk.retrieval_method,
                    )
                )
            else:
                truncated_chunks += 1
            continue

        blocks.append(block)
        total_chars += added_len
        sources.append(
            ContextSource(
                citation_index=citation_idx,
                chunk_id=chunk.chunk_id,
                document_id=chunk.document_id,
                source_filename=chunk.source_filename,
                page_number=chunk.page_number,
                section_heading=chunk.section_heading,
                excerpt=build_excerpt(chunk.content, max_chars=max_excerpt_chars),
                score=chunk.score,
                retrieval_method=chunk.retrieval_method,
            )
        )

    return BuiltContext(
        formatted_context="\n\n".join(blocks),
        sources=sources,
        total_chars=total_chars,
        truncated_chunks=truncated_chunks,
    )
