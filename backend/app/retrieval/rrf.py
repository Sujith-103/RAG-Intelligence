"""Reciprocal Rank Fusion (RRF) for combining ranked retrieval result lists."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from app.schemas.retrieval import RetrievalChunkResult


@dataclass
class _FusedEntry:
    representative: RetrievalChunkResult
    rrf_score: float = 0.0
    best_rank: int = 10**9
    ranks: dict[str, int] = field(default_factory=dict)
    raw_scores: dict[str, float] = field(default_factory=dict)


def reciprocal_rank_fusion(
    ranked_lists: dict[str, list[RetrievalChunkResult]],
    *,
    rrf_k: int = 60,
    top_k: int = 5,
) -> list[RetrievalChunkResult]:
    """Fuse ranked retrieval lists without mixing incompatible raw score scales.

    Formula: RRF_score(d) = sum_i (1 / (k + rank_i(d))) with 1-indexed ranks.
    Breaks ties deterministically by (-rrf_score, best_rank, str(chunk_id)).
    """
    if rrf_k < 1:
        raise ValueError("rrf_k must be a positive integer.")
    if top_k < 1:
        raise ValueError("top_k must be a positive integer.")

    entries: dict[uuid.UUID, _FusedEntry] = {}

    for source_name, results in ranked_lists.items():
        seen_in_source: set[uuid.UUID] = set()
        rank = 0
        for item in results:
            if item.chunk_id in seen_in_source:
                continue
            seen_in_source.add(item.chunk_id)
            rank += 1
            contribution = 1.0 / (rrf_k + rank)

            entry = entries.get(item.chunk_id)
            if entry is None:
                entry = _FusedEntry(representative=item)
                entries[item.chunk_id] = entry

            entry.rrf_score += contribution
            entry.best_rank = min(entry.best_rank, rank)
            entry.ranks[source_name] = rank
            entry.raw_scores[source_name] = item.score

    ordered = sorted(
        entries.values(),
        key=lambda e: (-e.rrf_score, e.best_rank, str(e.representative.chunk_id)),
    )[:top_k]

    fused_results: list[RetrievalChunkResult] = []
    for entry in ordered:
        base = entry.representative
        merged_meta = dict(base.metadata)
        merged_meta["rrf_k"] = rrf_k
        merged_meta["rrf_sources"] = sorted(entry.ranks.keys())
        merged_meta["strategy_ranks"] = dict(sorted(entry.ranks.items()))
        merged_meta["strategy_raw_scores"] = dict(sorted(entry.raw_scores.items()))
        fused_results.append(
            RetrievalChunkResult(
                chunk_id=base.chunk_id,
                document_id=base.document_id,
                knowledge_base_id=base.knowledge_base_id,
                chunk_index=base.chunk_index,
                content=base.content,
                score=round(entry.rrf_score, 6),
                distance=None,
                source_filename=base.source_filename,
                page_number=base.page_number,
                section_heading=base.section_heading,
                token_count=base.token_count,
                retrieval_method="hybrid",
                metadata=merged_meta,
            )
        )
    return fused_results
