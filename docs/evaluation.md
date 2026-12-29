# Phase 6 (Milestone 6.1) — RAG Evaluation Framework & Datasets

## 1. Architecture (`backend/app/evaluation/`)

Milestone 6.1 introduces a modular, provider-independent evaluation framework decoupled from FastAPI routes and UI components:

- **`types.py`** — `EvaluationMetric` ABC, `RetrievalEvalInput`, `RetrievalMetricsResult`, `AnswerEvalInput`, `AnswerMetricsResult`, `CaseEvaluationResult`, and `MetricSummary`.
- **`retrieval_metrics.py`** — Deterministic ranking metrics separating **document-level** and **chunk-level** relevance (`RetrievalEvaluator`).
- **`answer_metrics.py`** — Answer quality & citation accuracy metrics plus optional provider-independent `FaithfulnessJudge` interface (`AnswerEvaluator`).
- **`aggregation.py`** — Mean, min, max, median, and count summaries skipping undefined (`None`) values cleanly.
- **`io.py`** — Strict JSON and JSONL import/export parser/serializer (5 MB / 500-case caps).

## 2. Retrieval Metrics

All ranking metrics deduplicate retrieved IDs while preserving first-seen rank order (preventing duplicate chunks from inflating Recall/nDCG). When `relevant_ids` is empty, metrics return `None` so undefined ground truth is excluded from aggregates.

| Metric | Definition |
| :--- | :--- |
| **Precision@K** | `hits_in_top_k / K` |
| **Recall@K** | `hits_in_top_k / |relevant|` |
| **MRR** | Mean of `1 / rank` of the first relevant item (1-indexed) |
| **Hit Rate@K** | `1.0` if ≥1 relevant item appears in top-K, else `0.0` |
| **nDCG@K** | Binary DCG (`Σ rel_i / log₂(i+1)`) divided by ideal DCG@K |

Document-level (`doc_*`) and chunk-level (`chunk_*`) fields are always computed and reported separately.

## 3. Answer-Quality & Citation Metrics

| Metric | Method / Caveat |
| :--- | :--- |
| **Exact Match** | Normalized lowercase, citation-marker- and punctuation-stripped match |
| **Token F1** | SQuAD-style bag-of-tokens precision/recall harmonic mean |
| **Answer Relevance** | `answer_relevance_lexical` — keyword-coverage **heuristic** (NOT semantic equivalence) |
| **Groundedness** | Optional `FaithfulnessJudge` (`llm_judge`) or token-overlap **heuristic** (`heuristic`) |
| **Unsupported Claim Ratio** | Fraction of substantive answer sentences with <50% context token overlap (**heuristic**) |
| **Citation Coverage** | Unique cited sources divided by total context chunks (`[0, 1]`) |
| **Citation Precision / Recall** | Accuracy against expected chunk IDs (or doc IDs / source references when chunk IDs are absent) |

Heuristic outputs are never presented as calibrated probabilities or semantic truth.

## 4. Dataset Schema & Migration (`0004_eval_dataset_metadata`)

- `evaluation_datasets.knowledge_base_id` — nullable FK → `knowledge_bases.id` (`ON DELETE SET NULL`).
- `evaluation_dataset_items.expected_source_references_json` — JSON/JSONB list of expected filenames/refs.
- `evaluation_dataset_items.tags_json` — JSON/JSONB list of tags.
- `evaluation_dataset_items.metadata_json` — JSON/JSONB dict of optional case metadata.

## 5. Dataset API Endpoints (`/api/v1/evaluations`)

| Method | Path | Description |
| :--- | :--- | :--- |
| `POST` | `/datasets` | Create dataset (optional owner-verified `knowledge_base_id`) |
| `GET` | `/datasets` | Paginated list of user's datasets with `case_count` |
| `GET` | `/datasets/{dataset_id}` | Dataset details and test cases |
| `PATCH` | `/datasets/{dataset_id}` | Update name, description, or KB association |
| `DELETE` | `/datasets/{dataset_id}` | Delete dataset and cascade test cases (`204`) |
| `POST` | `/datasets/{dataset_id}/cases` | Add test case (verifies accessible doc/chunk IDs) |
| `GET` | `/datasets/{dataset_id}/cases` | Paginated test cases |
| `PATCH` | `/datasets/{dataset_id}/cases/{case_id}` | Update test case |
| `DELETE` | `/datasets/{dataset_id}/cases/{case_id}` | Delete test case (`204`) |
| `POST` | `/datasets/{dataset_id}/import` | Atomic validated JSON or JSONL bulk import |
| `GET` | `/datasets/{dataset_id}/export?format=json\|jsonl` | Download dataset as JSON or JSONL |

## 6. Known Limitations
- Execution runner and Recharts evaluation dashboard are planned for **Milestone 6.2**.
- Benchmarking and latency optimization are planned for **Milestone 6.3**.
- Live PostgreSQL + pgvector migration application remains pending Docker Desktop daemon availability.
