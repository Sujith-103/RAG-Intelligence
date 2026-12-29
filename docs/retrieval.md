# Retrieval Engine Architecture (Phase 3)

Documents the implemented retrieval engine across `backend/app/retrieval/`, `backend/app/services/retrieval_service.py`, `backend/app/api/v1/retrieval.py`, and the frontend Retrieval Playground (`/playground`).

> **Status:** Phase 3 Milestones **3.1**, **3.2**, and **3.3** implemented. Live PostgreSQL/pgvector execution remains pending until Docker Desktop daemon is running.

---

## Strategies

### 1. Dense Vector Retrieval (`dense.py`)
- Validates and normalizes the query via `QueryEmbeddingService` (strips control chars, bounds length).
- Reuses the lazy-loaded `EmbeddingProvider` (applies BGE query prompt prefix for `BAAI/bge-small-en-v1.5`).
- Strictly validates 384-dim finite floats.
- Runs pgvector `<=>` cosine distance inside PostgreSQL (`ix_chunk_embeddings_embedding_hnsw`), applies `distance <= 1.0 - similarity_threshold` before `LIMIT`, and returns `score = clamp(1 - d, -1.0, 1.0)`.
- Tie-breaking: `ORDER BY distance ASC, document_chunks.id ASC`.

### 2. Keyword Retrieval (`keyword.py`)
- Uses PostgreSQL generated `TSVECTOR` column `document_chunks.search_tsv` (GIN-indexed via `ix_document_chunks_search_tsv`).
- Parses user queries safely with `websearch_to_tsquery('english', :query)`.
- Ranks with `ts_rank_cd(search_tsv, ts_query)`.
- Tie-breaking: `ORDER BY rank DESC, document_chunks.id ASC`.

### 3. Hybrid Retrieval with Reciprocal Rank Fusion (`rrf.py` + `hybrid.py`)
- Never mixes raw cosine similarity and `ts_rank_cd` scores directly.
- Computes ranked-list fusion using:
  `RRF_score(d) = Σ 1 / (k + rank_i(d))` (1-indexed ranks, default `k = 60`).
- Deduplicates chunk IDs within each strategy and merges metadata (`strategy_ranks`, `strategy_raw_scores`, `rrf_sources`).
- Tie-breaking: `(-rrf_score, best_rank, str(chunk_id))`.
- Candidate pools (`RETRIEVAL_DENSE_CANDIDATE_K`, `RETRIEVAL_KEYWORD_CANDIDATE_K`) are intentionally decoupled from `RETRIEVAL_MAX_TOP_K` so RRF can fuse wider candidate lists before slicing to final `top_k`.

---

## Permission-Aware Retrieval
Every retrieval SQL query enforces document-level permissions **before** ranking and `LIMIT`:
```sql
documents.owner_id = :user_id
OR EXISTS (
  SELECT 1 FROM document_permissions
  WHERE document_id = documents.id AND user_id = :user_id
)
```
Additionally:
- `UnifiedRetrievalService` verifies KB access (`user_can_access_knowledge_base`) before dispatching any strategy (`404` otherwise).
- Only `documents.status = 'indexed'` chunks are ever returned.
- Projections omit `stored_filename`, `raw_text`, and raw vector blobs.
- Retrieved content is returned as untrusted data only—never executed as instructions.

---

## API Endpoint

`POST /api/v1/knowledge-bases/{kb_id}/search` (Bearer JWT, rate-limited)

Request:
```json
{
  "query": "How does hybrid retrieval merge rankings?",
  "strategy": "hybrid",
  "top_k": 5,
  "similarity_threshold": 0.2
}
```

Response (`200 OK`):
```json
{
  "query": "How does hybrid retrieval merge rankings?",
  "strategy": "hybrid",
  "results": [
    {
      "chunk_id": "...",
      "document_id": "...",
      "knowledge_base_id": "...",
      "chunk_index": 1,
      "content": "...",
      "score": 0.032522,
      "distance": null,
      "source_filename": "retrieval_spec.pdf",
      "page_number": 3,
      "section_heading": "Fusion",
      "token_count": 48,
      "retrieval_method": "hybrid",
      "metadata": {
        "rrf_k": 60,
        "rrf_sources": ["dense", "keyword"],
        "strategy_ranks": { "dense": 1, "keyword": 2 },
        "strategy_raw_scores": { "dense": 0.89, "keyword": 0.41 }
      }
    }
  ],
  "result_count": 1,
  "latency_ms": 12.4,
  "metadata": {
    "top_k": 5,
    "rrf_k": 60,
    "dense_candidates": 5,
    "keyword_candidates": 3
  }
}
```

---

## Configuration (`backend/.env`)
| Variable | Default | Description |
| :--- | :--- | :--- |
| `RETRIEVAL_DEFAULT_STRATEGY` | `hybrid` | Default strategy when omitted |
| `RETRIEVAL_DEFAULT_TOP_K` | `5` | Default result count |
| `RETRIEVAL_MAX_TOP_K` | `20` | Hard upper limit for API `top_k` |
| `RETRIEVAL_DENSE_CANDIDATE_K` | `20` | Dense candidate pool before RRF |
| `RETRIEVAL_KEYWORD_CANDIDATE_K` | `20` | Keyword candidate pool before RRF |
| `RETRIEVAL_RRF_K` | `60` | Reciprocal Rank Fusion rank constant |
| `RETRIEVAL_SIMILARITY_THRESHOLD` | `0.0` | Minimum cosine similarity `[-1.0, 1.0]` |
| `RETRIEVAL_MAX_QUERY_CHARS` | `2000` | Max normalized query length |
| `RETRIEVAL_TIMEOUT_MS` | `5000` | PostgreSQL `SET LOCAL statement_timeout` |
| `SEARCH_RATE_LIMIT_MAX_ATTEMPTS` | `60` | Search requests allowed per window |

---

## Known Limitations
- **Live PostgreSQL + pgvector/FTS execution untested:** Integration tests are skipped while Docker Desktop daemon is unavailable.
- **No LLM generation or reranker yet:** Scheduled for Phases 4 and 5.
