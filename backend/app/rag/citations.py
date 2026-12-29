"""Citation extraction and strict provenance validation against retrieved sources."""

from __future__ import annotations

import re

from app.rag.context_builder import ContextSource
from app.schemas.rag import CitationItem

_CITATION_MARKER_RE = re.compile(r"\[(\d+)\]")


def extract_and_validate_citations(
    answer_text: str,
    sources: list[ContextSource],
) -> tuple[list[CitationItem], list[int]]:
    """Map inline [N] markers strictly to retrieved ContextSource records.

    Returns (verified_citations, unverified_markers). Any marker outside
    1..len(sources) is rejected so fabricated citations are never returned.
    """
    source_by_index = {src.citation_index: src for src in sources}
    verified: list[CitationItem] = []
    seen_valid: set[int] = set()
    unverified: list[int] = []
    seen_invalid: set[int] = set()

    for match in _CITATION_MARKER_RE.finditer(answer_text):
        marker = int(match.group(1))
        src = source_by_index.get(marker)
        if src is None:
            if marker not in seen_invalid:
                seen_invalid.add(marker)
                unverified.append(marker)
            continue
        if marker in seen_valid:
            continue
        seen_valid.add(marker)
        verified.append(
            CitationItem(
                citation_id=src.citation_index,
                document_id=src.document_id,
                chunk_id=src.chunk_id,
                source_filename=src.source_filename,
                page_number=src.page_number,
                section_heading=src.section_heading,
                excerpt=src.excerpt,
                score=src.score,
                retrieval_method=src.retrieval_method,
            )
        )

    return verified, unverified
