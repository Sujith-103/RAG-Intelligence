import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../app/App";
import { ToastViewport } from "../components/ToastViewport";
import { useAuthStore } from "../stores/authStore";
import { useToastStore } from "../stores/toastStore";
import type { Conversation } from "../types/api";

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function sseResponse(events: Array<{ event: string; data: unknown }>) {
  const payload = events
    .map((e) => `event: ${e.event}\ndata: ${JSON.stringify(e.data)}\n\n`)
    .join("");
  const encoder = new TextEncoder();
  const stream = new ReadableStream({
    start(controller) {
      controller.enqueue(encoder.encode(payload));
      controller.close();
    },
  });
  return new Response(stream, {
    status: 200,
    headers: { "Content-Type": "text/event-stream" },
  });
}

function mockHealth() {
  return jsonResponse({
    status: "degraded",
    service: "RAG Intelligence",
    version: "0.1.0",
    environment: "development",
    timestamp: "2026-12-24T00:00:00Z",
    database: { status: "down", pgvector_available: false, latency_ms: 1, error: null },
    providers: {
      embedding_provider: "sentence_transformers",
      embedding_model: "BAAI/bge-small-en-v1.5",
      embedding_dim: 384,
      llm_provider: "groq",
      llm_model: "llama-3.3-70b-versatile",
      llm_configured: false,
    },
  });
}

function renderAssistant(authenticated = true) {
  useAuthStore.setState({
    user: authenticated
      ? {
          id: "u1",
          email: "alice@example.com",
          full_name: "Alice",
          is_active: true,
          settings_json: { theme: "dark", default_retrieval_strategy: "hybrid" },
          created_at: "2026-12-24T00:00:00Z",
        }
      : null,
    accessToken: authenticated ? "token" : null,
    refreshToken: authenticated ? "refresh" : null,
    initialized: true,
  });

  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/assistant"]}>
        <AppRoutes />
        <ToastViewport />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const SAMPLE_CONV: Conversation = {
  id: "conv-1",
  user_id: "u1",
  knowledge_base_id: "kb-1",
  title: "Hybrid Search",
  is_archived: false,
  mode: "qa",
  message_count: 2,
  created_at: "2026-12-24T00:00:00Z",
  updated_at: "2026-12-24T00:00:00Z",
};

describe("Milestone 4.3 AI Assistant & SSE Streaming UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useToastStore.setState({ toasts: [] });
  });

  it("redirects unauthenticated users to login", async () => {
    renderAssistant(false);
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("loads conversation, expands citation details, renames and deletes conversation", async () => {
    const user = userEvent.setup();
    let conversations = [SAMPLE_CONV];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/health")) return mockHealth();
      if (url.endsWith("/knowledge-bases")) {
        return jsonResponse({
          items: [
            {
              id: "kb-1",
              owner_id: "u1",
              name: "Engineering Docs",
              description: null,
              document_count: 2,
              created_at: "2026-12-24T00:00:00Z",
              updated_at: "2026-12-24T00:00:00Z",
            },
          ],
          total: 1,
        });
      }
      if (url.includes("/conversations?") || url.endsWith("/conversations")) {
        return jsonResponse({
          items: conversations,
          total: conversations.length,
          page: 1,
          page_size: 50,
          has_more: false,
        });
      }
      if (url.endsWith("/conversations/conv-1") && init?.method === "PATCH") {
        const body = JSON.parse(String(init.body)) as { title: string };
        conversations = [{ ...SAMPLE_CONV, title: body.title }];
        return jsonResponse(conversations[0]);
      }
      if (url.endsWith("/conversations/conv-1") && init?.method === "DELETE") {
        conversations = [];
        return new Response(null, { status: 204 });
      }
      if (url.endsWith("/conversations/conv-1")) {
        return jsonResponse({
          conversation: conversations[0] ?? SAMPLE_CONV,
          total_messages: 2,
          messages: [
            {
              id: "m-1",
              conversation_id: "conv-1",
              role: "user",
              content: "How does RRF work?",
              token_count: 5,
              model_used: null,
              retrieval_strategy: null,
              retrieval_latency_ms: null,
              generation_latency_ms: null,
              insufficient_evidence: false,
              citations: [],
              created_at: "2026-12-24T00:00:00Z",
            },
            {
              id: "m-2",
              conversation_id: "conv-1",
              role: "assistant",
              content: "RRF combines ranked lists using 1/(k+rank) [1].",
              token_count: 10,
              model_used: "llama-3.3-70b-versatile",
              retrieval_strategy: "hybrid",
              retrieval_latency_ms: 12,
              generation_latency_ms: 45,
              insufficient_evidence: false,
              citations: [
                {
                  id: "cit-1",
                  citation_index: 1,
                  document_id: "doc-1",
                  chunk_id: "chunk-1",
                  document_title: "rag_spec.pdf",
                  page_number: 3,
                  section_heading: "Fusion",
                  excerpt: "Reciprocal Rank Fusion sums 1/(k+rank).",
                  score: 0.032,
                },
              ],
              created_at: "2026-12-24T00:00:01Z",
            },
          ],
        });
      }
      return jsonResponse({}, 404);
    });

    renderAssistant();
    await user.click(await screen.findByText("Hybrid Search"));

    expect(
      await screen.findByText("RRF combines ranked lists using 1/(k+rank) [1]."),
    ).toBeInTheDocument();

    // Expand citation pill
    await user.click(screen.getByRole("button", { name: /\[1\].*rag_spec\.pdf/i }));
    expect(
      await screen.findByText(/Reciprocal Rank Fusion sums 1\/\(k\+rank\)\./i),
    ).toBeInTheDocument();

    // Rename conversation
    await user.click(screen.getByRole("button", { name: "Rename Hybrid Search" }));
    const renameInput = screen.getByLabelText("Rename conversation title");
    await user.clear(renameInput);
    await user.type(renameInput, "RRF Notes");
    await user.click(screen.getByRole("button", { name: "Save conversation name" }));
    expect((await screen.findAllByText("RRF Notes")).length).toBeGreaterThanOrEqual(1);

    // Delete with confirmation
    await user.click(screen.getByRole("button", { name: "Delete RRF Notes" }));
    expect(await screen.findByRole("dialog")).toHaveTextContent('Delete "RRF Notes"?');
    await user.click(screen.getByRole("button", { name: "Delete conversation" }));
    await waitFor(() => {
      expect(screen.getByText(/No conversations yet/i)).toBeInTheDocument();
    });
  });

  it("streams SSE tokens and surfaces stream error with retry", async () => {
    const user = userEvent.setup();
    let failStream = true;
    const savedMessages: Array<Record<string, unknown>> = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/health")) return mockHealth();
      if (url.endsWith("/knowledge-bases")) {
        return jsonResponse({
          items: [
            {
              id: "kb-1",
              owner_id: "u1",
              name: "Docs",
              description: null,
              document_count: 1,
              created_at: "2026-12-24T00:00:00Z",
              updated_at: "2026-12-24T00:00:00Z",
            },
          ],
          total: 1,
        });
      }
      if (url.endsWith("/conversations") && init?.method === "POST") {
        return jsonResponse(SAMPLE_CONV, 201);
      }
      if (url.includes("/conversations?") || url.endsWith("/conversations")) {
        return jsonResponse({
          items: [],
          total: 0,
          page: 1,
          page_size: 50,
          has_more: false,
        });
      }
      if (url.endsWith("/conversations/conv-1/messages/stream")) {
        if (failStream) {
          return sseResponse([
            {
              event: "message_start",
              data: {
                conversation_id: "conv-1",
                retrieval_strategy: "hybrid",
                retrieval_latency_ms: 8,
                insufficient_evidence: false,
              },
            },
            {
              event: "error",
              data: { code: "llm_not_configured", message: "API key is not configured for groq." },
            },
          ]);
        }
        const assistantMsg = {
          id: "m-2",
          conversation_id: "conv-1",
          role: "assistant",
          content: "Grounded answer [1].",
          token_count: 5,
          model_used: "llama-3.3-70b-versatile",
          retrieval_strategy: "hybrid",
          retrieval_latency_ms: 8,
          generation_latency_ms: 20,
          insufficient_evidence: false,
          citations: [],
          created_at: "2026-12-24T00:00:01Z",
        };
        savedMessages.push(assistantMsg);
        return sseResponse([
          {
            event: "message_start",
            data: {
              conversation_id: "conv-1",
              retrieval_strategy: "hybrid",
              retrieval_latency_ms: 8,
              insufficient_evidence: false,
            },
          },
          { event: "token", data: { text: "Grounded " } },
          { event: "token", data: { text: "answer [1]." } },
          {
            event: "message_complete",
            data: {
              conversation: SAMPLE_CONV,
              user_message: { ...assistantMsg, id: "m-1", role: "user", content: "What is RAG?" },
              assistant_message: assistantMsg,
              insufficient_evidence: false,
              unverified_citation_markers: [],
              provider: "groq",
              usage: null,
            },
          },
        ]);
      }
      if (url.endsWith("/conversations/conv-1")) {
        return jsonResponse({
          conversation: SAMPLE_CONV,
          messages: savedMessages,
          total_messages: savedMessages.length,
        });
      }
      return jsonResponse({}, 404);
    });

    renderAssistant();
    await screen.findByText(/Ask your knowledge base/i);

    const composer = screen.getByLabelText("Ask a question");
    await waitFor(() => {
      expect(composer).toBeEnabled();
    });
    await user.type(composer, "What is RAG?");
    await user.click(screen.getByRole("button", { name: "Send message" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "API key is not configured for groq.",
    );

    failStream = false;
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Grounded answer [1].")).toBeInTheDocument();
  });
});
