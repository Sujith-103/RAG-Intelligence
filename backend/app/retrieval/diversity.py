"""Deterministic Maximal Marginal Relevance (MMR) diversity selection."""

from __future__ import annotations

import re

from app.schemas.retrieval import RetrievalChunkResult

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _token_set(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.lower()))


def jaccard_similarity(a: set[str], b: set[str]) -> float:
    """Compute Jaccard similarity over two token sets in [0.0, 1.0]."""
    if not a and not b:
        return 0.0
    inter_size = len(a & b)
    union_size = len(a) + len(b) - inter_size
    return (inter_size / union_size) if union_size else 0.0


def apply_mmr_diversity(
    candidates: list[RetrievalChunkResult],
    *,
    top_k: int,
    lambda_param: float = 0.7,
) -> list[RetrievalChunkResult]:
    """Select diverse high-relevance chunks using Maximal Marginal Relevance.

    MMR(d) = lambda * rel_norm(d) - (1 - lambda) * max_{s in selected} sim(d, s)
    Uses an incremental max-redundancy cache (O(k*n) instead of O(k^2*n)) and
    deterministic tie-breaking by original candidate index.
    """
    if top_k <= 0 or not candidates:
        return []
    if not (0.0 <= lambda_param <= 1.0):
        raise ValueError("lambda_param must be between 0.0 and 1.0.")
    if len(candidates) <= 1 or lambda_param == 1.0:
        return candidates[:top_k]

    raw_scores = [float(c.score) for c in candidates]
    min_s = min(raw_scores)
    max_s = max(raw_scores)
    span = max_s - min_s
    norm_scores = [((s - min_s) / span) if span > 1e-12 else 1.0 for s in raw_scores]
    tokens = [_token_set(c.content) for c in candidates]

    n = len(candidates)
    selected = [False] * n
    max_redundancy = [0.0] * n
    selected_indices: list[int] = []
    one_minus_lambda = 1.0 - lambda_param

    while len(selected_indices) < min(top_k, n):
        best_idx = -1
        best_mmr = -1e18

        for idx in range(n):
            if selected[idx]:
                continue
            mmr = lambda_param * norm_scores[idx] - one_minus_lambda * max_redundancy[idx]
            if best_idx == -1 or mmr > best_mmr + 1e-12 or (
                abs(mmr - best_mmr) <= 1e-12 and idx < best_idx
            ):
                best_mmr = mmr
                best_idx = idx

        selected[best_idx] = True
        selected_indices.append(best_idx)
        chosen_tokens = tokens[best_idx]
        for idx in range(n):
            if not selected[idx]:
                sim = jaccard_similarity(tokens[idx], chosen_tokens)
                if sim > max_redundancy[idx]:
                    max_redundancy[idx] = sim

    return [candidates[idx] for idx in selected_indices]
