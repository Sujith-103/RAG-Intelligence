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

function renderAt(path: string) {
  useAuthStore.setState({
    user: {
      id: "u1",
      email: "alice@example.com",
      full_name: "Alice",
      is_active: true,
      settings_json: {
        theme: "dark",
        default_retrieval_strategy: "hybrid",
        default_top_k: 5,
        default_answer_mode: "detailed",
        default_rerank_enabled: false,
        default_response_length: "balanced",
      },
      created_at: "2026-12-24T00:00:00Z",
    },
    accessToken: "token",
    refreshToken: "refresh",
    initialized: true,
  });

  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
        <ToastViewport />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const CONV: Conversation = {
  id: "conv-1",
  user_id: "u1",
  knowledge_base_id: "kb-1",
  title: "Policy Comparison",
  is_archived: false,
  mode: "qa",
  message_count: 2,
  created_at: "2026-12-24T00:00:00Z",
  updated_at: "2026-12-24T00:00:00Z",
};

describe("Phase 5 Advanced RAG Controls, Memory & Settings", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useToastStore.setState({ toasts: [] });
  });

  it("sends answer mode, rerank, mmr and doc filter; renders conflict indicator and memory actions", async () => {
    const user = userEvent.setup();
    const streamCapture: { body: Record<string, unknown> | null } = { body: null };
    let memorySummary: string | null = "Earlier summary about retention.";

    const assistantMsg = {
      id: "m-2",
      conversation_id: "conv-1",
      role: "assistant",
      content: "Policies conflict: 30 days [1] vs 90 days [2].",
      token_count: 10,
      model_used: "llama-3.3-70b-versatile",
      retrieval_strategy: "hybrid",
      retrieval_latency_ms: 10,
      generation_latency_ms: 30,
      insufficient_evidence: false,
      citations: [],
      created_at: "2026-12-24T00:00:01Z",
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/health")) return mockHealth();
      if (url.endsWith("/knowledge-bases")) {
        return jsonResponse({
          items: [
            {
              id: "kb-1",
              owner_id: "u1",
              name: "Policies",
              description: null,
              document_count: 2,
              created_at: "2026-12-24T00:00:00Z",
              updated_at: "2026-12-24T00:00:00Z",
            },
          ],
          total: 1,
        });
      }
      if (url.includes("/knowledge-bases/kb-1/documents")) {
        return jsonResponse({
          items: [
            {
              id: "doc-a",
              knowledge_base_id: "kb-1",
              owner_id: "u1",
              title: "Policy A",
              original_filename: "policy_a.pdf",
              source_type: "pdf",
              mime_type: "application/pdf",
              file_size_bytes: 1000,
              page_count: 1,
              chunk_count: 2,
              status: "indexed",
              error_message: null,
              metadata_json: {},
              processed_at: "2026-12-24T00:00:00Z",
              created_at: "2026-12-24T00:00:00Z",
              updated_at: "2026-12-24T00:00:00Z",
            },
          ],
          total: 1,
          page: 1,
          page_size: 50,
          has_more: false,
        });
      }
      if (url.includes("/conversations?") || url.endsWith("/conversations")) {
        return jsonResponse({
          items: [CONV],
          total: 1,
          page: 1,
          page_size: 50,
          has_more: false,
        });
      }
      if (url.endsWith("/conversations/conv-1")) {
        return jsonResponse({
          conversation: CONV,
          messages: streamCapture.body ? [assistantMsg] : [],
          total_messages: streamCapture.body ? 1 : 0,
        });
      }
      if (url.endsWith("/conversations/conv-1/memory/summarize?force=true")) {
        memorySummary = "Updated retention summary.";
        return jsonResponse({
          conversation_id: "conv-1",
          summary: memorySummary,
          summary_up_to_message_id: "m-1",
          total_messages: 2,
          summarized: true,
          reason: null,
        });
      }
      if (url.endsWith("/conversations/conv-1/memory") && init?.method === "DELETE") {
        memorySummary = null;
        return jsonResponse({
          conversation_id: "conv-1",
          summary: null,
          summary_up_to_message_id: null,
          total_messages: 2,
          summarized: false,
          reason: null,
        });
      }
      if (url.endsWith("/conversations/conv-1/memory")) {
        return jsonResponse({
          conversation_id: "conv-1",
          summary: memorySummary,
          summary_up_to_message_id: memorySummary ? "m-1" : null,
          total_messages: 2,
          summarized: false,
          reason: null,
        });
      }
      if (url.endsWith("/conversations/conv-1/messages/stream")) {
        streamCapture.body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        return sseResponse([
          { event: "token", data: { text: assistantMsg.content } },
          {
            event: "message_complete",
            data: {
              conversation: CONV,
              user_message: { ...assistantMsg, id: "m-1", role: "user", content: "Compare?" },
              assistant_message: assistantMsg,
              answer_mode: "compare",
              insufficient_evidence: false,
              unverified_citation_markers: [],
              evidence_indicators: {
                supporting_source_count: 2,
                distinct_document_count: 2,
                context_chunk_count: 2,
                citation_coverage_ratio: 1.0,
                insufficient_evidence: false,
                potential_conflict_detected: true,
              },
              provider: "groq",
              usage: null,
            },
          },
        ]);
      }
      return jsonResponse({}, 404);
    });

    renderAt("/assistant");
    await user.click(await screen.findByText("Policy Comparison"));

    // Open advanced RAG controls
    await user.click(await screen.findByRole("button", { name: /RAG controls/i }));
    await user.click(screen.getByRole("button", { name: "Compare" }));
    await user.click(screen.getByLabelText("Enable reranking"));
    await user.click(screen.getByLabelText("MMR diversity"));
    await user.click(await screen.findByLabelText("policy_a.pdf"));

    // Verify memory summary visible, summarize, then clear
    expect(await screen.findByText("Earlier summary about retention.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Summarize memory" }));
    expect(await screen.findByText("Updated retention summary.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Clear memory" }));
    expect(await screen.findByText(/No persisted summary yet/i)).toBeInTheDocument();

    // Send message and verify Phase 5 payload + conflict indicator rendered
    const composer = screen.getByLabelText("Ask a question");
    await waitFor(() => expect(composer).toBeEnabled());
    await user.type(composer, "Compare retention rules");
    await user.click(screen.getByRole("button", { name: "Send message" }));

    expect(
      await screen.findByText(/Potential conflict detected across sources/i),
    ).toBeInTheDocument();
    expect(await screen.findByText(/2 sources cited across 2 docs/i)).toBeInTheDocument();
    expect(streamCapture.body).toMatchObject({
      answer_mode: "compare",
      rerank: true,
      mmr_diversity: true,
      document_ids: ["doc-a"],
    });
  }, 15000);

  it("persists Phase 5 default answer mode, reranking and response length in Settings", async () => {
    const user = userEvent.setup();
    let sentSettings: Record<string, unknown> | null = null;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/health")) return mockHealth();
      if (url.endsWith("/auth/me/settings") && init?.method === "PATCH") {
        sentSettings = JSON.parse(String(init.body)) as Record<string, unknown>;
        return jsonResponse({
          id: "u1",
          email: "alice@example.com",
          full_name: "Alice",
          is_active: true,
          settings_json: sentSettings,
          created_at: "2026-12-24T00:00:00Z",
        });
      }
      return jsonResponse({}, 404);
    });

    renderAt("/settings");
    await user.selectOptions(await screen.findByLabelText("Default answer mode"), "compare");
    await user.selectOptions(screen.getByLabelText("Preferred response length"), "comprehensive");
    await user.click(screen.getByLabelText("Enable reranking by default"));
    await user.click(screen.getByRole("button", { name: "Save preferences" }));

    expect(await screen.findByText("Preferences saved to your account.")).toBeInTheDocument();
    expect(sentSettings).toMatchObject({
      default_answer_mode: "compare",
      default_response_length: "comprehensive",
      default_rerank_enabled: true,
    });
  });
});
