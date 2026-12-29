r"""Repeatable CLI benchmark suite comparing retrieval, reranking, MMR, and context budgets.

Usage (from backend/):
    .\.venv\Scripts\python.exe scripts/run_benchmark.py --iterations 40 --docs 200
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import Settings
from app.evaluation.answer_metrics import groundedness_lexical
from app.evaluation.benchmark import run_benchmark
from app.rag.context_builder import build_rag_context
from app.retrieval.diversity import apply_mmr_diversity
from app.retrieval.reranker import LexicalOverlapReranker
from app.retrieval.rrf import reciprocal_rank_fusion
from app.schemas.retrieval import RetrievalChunkResult


def _build_synthetic_chunks(count: int) -> list[RetrievalChunkResult]:
    topics = [
        "pgvector cosine similarity search with hnsw index tuning for low latency",
        "postgresql full text search using tsvector gin index and websearch_to_tsquery",
        "reciprocal rank fusion merges ranked retrieval lists without score calibration",
        "hybrid retrieval balances semantic recall and exact identifier precision",
        "citation grounded rag generation prevents hallucinations with source excerpts",
    ]
    chunks: list[RetrievalChunkResult] = []
    for i in range(count):
        topic = topics[i % len(topics)]
        chunks.append(
            RetrievalChunkResult(
                chunk_id=uuid.uuid4(),
                document_id=uuid.uuid4(),
                knowledge_base_id=uuid.uuid4(),
                chunk_index=i,
                content=f"Passage {i}: {topic}. Extra detail token_{i % 17}.",
                score=round(1.0 - (i / max(count, 1)) * 0.6, 6),
                source_filename=f"doc_{i % 10}.pdf",
                page_number=(i % 8) + 1,
                section_heading=f"Section {i % 5}",
                token_count=18,
                retrieval_method="hybrid",
            )
        )
    return chunks


def main() -> None:
    parser = argparse.ArgumentParser(description="Run synthetic RAG Intelligence benchmarks.")
    parser.add_argument("--iterations", type=int, default=40)
    parser.add_argument("--docs", type=int, default=120)
    args = parser.parse_args()

    chunks = _build_synthetic_chunks(args.docs)
    dense_list = chunks[:30]
    kw_list = list(reversed(chunks[:25]))
    reranker = LexicalOverlapReranker()
    query = "reciprocal rank fusion hybrid retrieval"
    settings = Settings(environment="testing")
    ctx_texts = [c.content for c in chunks[:10]]
    answer = (
        "Reciprocal rank fusion merges ranked retrieval lists. "
        "Hybrid retrieval balances semantic recall and exact identifier precision."
    )

    results = [
        run_benchmark(
            "rrf_fusion_top5",
            lambda: reciprocal_rank_fusion(
                {"dense": dense_list, "keyword": kw_list}, rrf_k=60, top_k=5
            ),
            iterations=args.iterations,
        ),
        run_benchmark(
            "rrf_fusion_top20",
            lambda: reciprocal_rank_fusion(
                {"dense": dense_list, "keyword": kw_list}, rrf_k=60, top_k=20
            ),
            iterations=args.iterations,
        ),
        run_benchmark(
            "rerank_lexical_15_to_5",
            lambda: reranker.rerank(query=query, candidates=chunks[:15], top_k=5),
            iterations=args.iterations,
        ),
        run_benchmark(
            "mmr_diversity_15_to_5",
            lambda: apply_mmr_diversity(chunks[:15], top_k=5, lambda_param=0.7),
            iterations=args.iterations,
        ),
        run_benchmark(
            "context_builder_4k_chars",
            lambda: build_rag_context(chunks[:12], max_context_chars=4000, max_chunks=6),
            iterations=args.iterations,
        ),
        run_benchmark(
            "context_builder_12k_chars",
            lambda: build_rag_context(
                chunks[:12], max_context_chars=settings.rag_max_context_chars, max_chunks=6
            ),
            iterations=args.iterations,
        ),
        run_benchmark(
            "groundedness_lexical_heuristic",
            lambda: groundedness_lexical(answer, ctx_texts),
            iterations=args.iterations,
        ),
    ]

    print(
        json.dumps(
            {
                "mode": "synthetic_in_process",
                "note": (
                    "Excludes live PostgreSQL/pgvector, embedding inference, and LLM API latency."
                ),
                "docs_fixture_count": args.docs,
                "iterations": args.iterations,
                "benchmarks": [r.to_dict() for r in results],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
