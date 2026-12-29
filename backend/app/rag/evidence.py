"""Multi-document evidence grouping, overlap detection, and bounded context organization."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field

from app.rag.context_builder import ContextSource, build_excerpt, sanitize_untrusted_text
from app.schemas.retrieval import RetrievalChunkResult

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _token_set(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.lower()))


@dataclass(frozen=True)
class DocumentEvidenceGroup:
    """Chunks grouped under a single authorized source document."""

    document_id: uuid.UUID
    source_filename: str
    sources: list[ContextSource]


@dataclass(frozen=True)
class OrganizedEvidence:
    """Document-grouped evidence package ready for multi-document reasoning/comparison."""

    formatted_context: str
    groups: list[DocumentEvidenceGroup]
    sources: list[ContextSource]
    total_chars: int
    truncated_chunks: int
    overlapping_pairs: list[tuple[int, int]] = field(default_factory=list)


def organize_multi_document_evidence(
    chunks: list[RetrievalChunkResult],
    *,
    max_context_chars: int = 12000,
    max_chunks: int = 6,
    max_excerpt_chars: int = 320,
    overlap_threshold: float = 0.75,
) -> OrganizedEvidence:
    """Deduplicate, group by document preserving boundaries, and detect high-overlap passages."""
    if max_context_chars <= 0 or max_chunks <= 0 or not chunks:
        return OrganizedEvidence(
            formatted_context="",
            groups=[],
            sources=[],
            total_chars=0,
            truncated_chunks=0,
        )

    seen_ids: set[uuid.UUID] = set()
    selected: list[RetrievalChunkResult] = []
    truncated = 0

    for chunk in chunks:
        if chunk.chunk_id in seen_ids:
            continue
        seen_ids.add(chunk.chunk_id)
        if len(selected) >= max_chunks:
            truncated += 1
            continue
        selected.append(chunk)

    # Group by document while preserving rank order of first appearance.
    grouped_chunks: dict[uuid.UUID, list[RetrievalChunkResult]] = {}
    doc_names: dict[uuid.UUID, str] = {}
    for chunk in selected:
        grouped_chunks.setdefault(chunk.document_id, []).append(chunk)
        doc_names.setdefault(chunk.document_id, chunk.source_filename)

    groups: list[DocumentEvidenceGroup] = []
    all_sources: list[ContextSource] = []
    blocks: list[str] = []
    total_chars = 0
    citation_idx = 0

    for doc_id, doc_chunks in grouped_chunks.items():
        # Reading order inside each document improves coherence during comparison/summarization.
        ordered_doc_chunks = sorted(doc_chunks, key=lambda c: c.chunk_index)
        doc_sources: list[ContextSource] = []
        source_blocks: list[str] = []
        safe_doc_name = sanitize_untrusted_text(doc_names[doc_id])
        doc_header = f'<document name="{safe_doc_name}">'
        doc_footer = "</document>"

        for chunk in ordered_doc_chunks:
            next_idx = citation_idx + 1
            meta_parts = [f'id="{next_idx}"', f'file="{safe_doc_name}"']
            if chunk.page_number is not None:
                meta_parts.append(f'page="{chunk.page_number}"')
            if chunk.section_heading:
                meta_parts.append(f'section="{sanitize_untrusted_text(chunk.section_heading)}"')
            safe_content = sanitize_untrusted_text(chunk.content.strip())
            src_block = f"<source {' '.join(meta_parts)}>\n{safe_content}\n</source>"

            projected_overhead = len(doc_header) + len(doc_footer) + 4 if not source_blocks else 2
            if total_chars + len(src_block) + projected_overhead > max_context_chars:
                truncated += 1
                continue

            citation_idx = next_idx
            total_chars += len(src_block) + projected_overhead
            source_blocks.append(src_block)
            src = ContextSource(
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
            doc_sources.append(src)
            all_sources.append(src)

        if source_blocks:
            blocks.append(f"{doc_header}\n" + "\n\n".join(source_blocks) + f"\n{doc_footer}")
            groups.append(
                DocumentEvidenceGroup(
                    document_id=doc_id,
                    source_filename=doc_names[doc_id],
                    sources=doc_sources,
                )
            )

    # Detect high-overlap passages across different sources for awareness.
    overlaps: list[tuple[int, int]] = []
    source_tokens = [_token_set(s.excerpt) for s in all_sources]
    for i in range(len(all_sources)):
        if not source_tokens[i]:
            continue
        for j in range(i + 1, len(all_sources)):
            if not source_tokens[j]:
                continue
            inter = len(source_tokens[i] & source_tokens[j])
            union = len(source_tokens[i] | source_tokens[j])
            if union and (inter / union) >= overlap_threshold:
                overlaps.append((all_sources[i].citation_index, all_sources[j].citation_index))

    return OrganizedEvidence(
        formatted_context="\n\n".join(blocks),
        groups=groups,
        sources=all_sources,
        total_chars=total_chars,
        truncated_chunks=truncated,
        overlapping_pairs=overlaps,
    )
