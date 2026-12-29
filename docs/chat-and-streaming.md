# AI Assistant, Conversations & Streaming Architecture (Phase 4)

Documents Milestones **4.2** (Persistent Conversations) and **4.3** (AI Assistant UI & SSE Streaming). See [rag-generation.md](rag-generation.md) for Milestone 4.1 LLM & grounding details.

---

## Database Schema (Migration `0003_conv_kb_archive`)
Reuses existing `conversations`, `messages`, and `citations` tables from `0001_initial_schema.py`, adding:
- `conversations.knowledge_base_id` (`UUID`, nullable FK → `knowledge_bases.id`, `ON DELETE SET NULL`, indexed) — deleting a KB preserves chat history and flags the UI to pick another KB.
- `conversations.is_archived` (`BOOLEAN`, default `false`).
- `passive_deletes=True` on ORM cascade relationships so deleting a conversation drops messages and citations efficiently.

## Persistence & History Rules
- **Atomic turn persistence:** User message, assistant message, and verified `Citation` rows commit together in **one transaction only after generation completes**. A failed LLM call or stream error never leaves corrupted/partial assistant records.
- **Deterministic auto-title:** First user question derives a concise title (max 60 chars, word-boundary trimmed) without spending an extra LLM call. Users can rename conversations inline.
- **Bounded follow-up context:** Loads at most `CHAT_HISTORY_MAX_MESSAGES` (default `10`) within `CHAT_HISTORY_MAX_CHARS` (default `6000`). System messages are strictly excluded from history so prior turns cannot override `GROUNDED_SYSTEM_PROMPT`.

## SSE Streaming Contract
Endpoint: `POST /api/v1/conversations/{conversation_id}/messages/stream` (`text/event-stream`, Bearer JWT, rate-limited)

| Event | Payload | Purpose |
| :--- | :--- | :--- |
| `message_start` | `{ conversation_id, retrieval_strategy, retrieval_latency_ms, insufficient_evidence }` | Emitted after permission-aware retrieval completes |
| `token` | `{ text }` | Incremental token forwarded directly from `LLMProvider.stream()` |
| `citation` | `CitationItem` | Emitted once per verified `[N]` citation referenced in the completed answer |
| `message_complete` | `ChatTurnResponse` | Final persisted turn (`conversation`, `user_message`, `assistant_message`, metadata) |
| `error` | `{ code, message }` | Safe structured error if auth, retrieval, streaming, or persistence fails |

*Empty retrieval skips LLM streaming and emits `message_start` → `message_complete` with `insufficient_evidence: true` (no fake token splitting).*

## Endpoints
| Method | Path | Status | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/conversations` | `201` | Create conversation linked to an accessible KB |
| `GET` | `/api/v1/conversations` | `200` | Paginated list (`include_archived`, `page`, `page_size`) |
| `GET` | `/api/v1/conversations/{id}` | `200` | Conversation details + recent messages & citations |
| `PATCH` | `/api/v1/conversations/{id}` | `200` | Rename, archive, or switch KB |
| `DELETE` | `/api/v1/conversations/{id}` | `204` | Delete conversation (cascades messages & citations) |
| `GET` | `/api/v1/conversations/{id}/messages` | `200` | Paginated message history with citations |
| `POST` | `/api/v1/conversations/{id}/messages` | `201` | Non-streaming grounded RAG turn (rate-limited) |
| `POST` | `/api/v1/conversations/{id}/messages/stream` | `200` | Real SSE streaming RAG turn (rate-limited) |

## Frontend Components (`frontend/src/features/assistant/`)
- `ConversationSidebar.tsx` — New chat, history list, inline rename, delete trigger
- `KnowledgeBasePicker.tsx` — KB & retrieval strategy (`hybrid`/`dense`/`keyword`) selector
- `MessageList.tsx` — Bubbles, timestamps, streaming cursor, insufficient-evidence badge, copy & retry
- `CitationList.tsx` — Expandable verified citation pills with excerpt & copy button
- `MessageComposer.tsx` — Multiline input (`Enter` send, `Shift+Enter` newline), char bound, stop button
- `AssistantPage.tsx` — Coordinates TanStack Query cache, `AbortController` SSE streaming, dialogs & toasts

## Known Limitations
- **Live Groq/Ollama calls not manually executed yet** (no `GROQ_API_KEY` set; Ollama daemon stopped).
- **Live PostgreSQL + pgvector execution untested** while Docker Desktop daemon is unavailable.
- **No conversation summarization or multi-doc comparison yet:** Scheduled for **Phase 5**.
