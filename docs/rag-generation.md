# Grounded RAG Generation Architecture (Phase 4 — Milestone 4.1)

Documents the LLM provider layer, context construction, prompt-injection defenses, citation validation, and orchestration service.

> **Status:** Milestone 4.1 complete. Milestone 4.2 (Persistent Conversations) and Milestone 4.3 (Chat UI & SSE Streaming) are pending.

---

## LLM Provider Abstraction (`backend/app/providers/`)
- **`LLMProvider` (`llm.py`):** Provider-independent async interface with `generate()` and `stream()`.
- **`OpenAICompatibleLLMProvider` (`openai_compatible.py`):** Async `httpx` client speaking the OpenAI chat-completions REST/SSE protocol across:
  - **Groq** (`https://api.groq.com/openai/v1`, API key required)
  - **OpenAI / OpenAI-compatible** (`https://api.openai.com/v1`, API key required)
  - **Ollama** (`http://localhost:11434/v1`, API key not required)
- **Retry policy:** Retries only transient errors (`429`, `502`, `503`, `504`, timeouts, network resets) with bounded exponential backoff (`max_retries`). Auth failures (`401`/`403`) and context-length errors (`400`/`413`) fail immediately without retrying.
- **Secret protection:** API keys are never logged or echoed in error messages. Missing API keys fail gracefully at generation time (`503 llm_not_configured`) rather than crashing app startup.

---

## RAG Orchestration Flow (`backend/app/services/rag_service.py`)
1. `UnifiedRetrievalService.search_knowledge_base()` enforces auth, KB access, and document-level SQL permissions (Phase 3).
2. Empty retrieval immediately returns `insufficient_evidence=True` with `INSUFFICIENT_CONTEXT_ANSWER` without invoking the LLM.
3. `build_rag_context()` deduplicates chunk IDs, enforces `RAG_MAX_CHUNKS_IN_CONTEXT` & `RAG_MAX_CONTEXT_CHARS`, neutralizes delimiter-spoofing tags (`</retrieved_context>`, `<system>`, `</source>`), and creates ground-truth `ContextSource` records.
4. `GROUNDED_SYSTEM_PROMPT` stays strictly at index 0; any `system` messages injected via conversation history are stripped.
5. `extract_and_validate_citations()` parses `[N]` markers strictly against retrieved `ContextSource` records—fabricated markers (e.g., `[99]`) are rejected and reported in `unverified_citation_markers`.

---

## Configuration (`backend/.env`)
| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | `groq` | `groq`, `ollama`, or `openai` |
| `LLM_MODEL` | `llama-3.3-70b-versatile` | Model name sent to provider |
| `GROQ_API_KEY` | *(empty)* | Groq credential (required only when generating via Groq) |
| `GROQ_BASE_URL` | `https://api.groq.com/openai/v1` | Groq OpenAI-compatible base URL |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Local Ollama base URL |
| `OPENAI_API_KEY` | *(empty)* | Optional OpenAI-compatible credential |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | Optional OpenAI-compatible base URL |
| `LLM_TEMPERATURE` | `0.2` | Generation temperature |
| `LLM_MAX_OUTPUT_TOKENS` | `1024` | Max output token budget |
| `LLM_TIMEOUT_SECONDS` | `30` | HTTP request timeout |
| `LLM_MAX_RETRIES` | `2` | Bounded retry attempts for transient failures |
| `RAG_MAX_CONTEXT_CHARS` | `12000` | Max formatted context characters |
| `RAG_MAX_CHUNKS_IN_CONTEXT` | `6` | Max chunks included in prompt |
| `RAG_MAX_EXCERPT_CHARS` | `320` | Max citation excerpt length |

---

## Known Limitations
- **Real Groq API quota not exercised:** Automated tests use `httpx.MockTransport` and fake providers.
- **No chat API or persistence wiring yet:** Scheduled for Milestone 4.2 (using existing `conversations`, `messages`, and `citations` models) and Milestone 4.3 (SSE UI).
