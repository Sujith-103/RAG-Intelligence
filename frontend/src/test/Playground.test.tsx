import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../app/App";
import { useAuthStore } from "../stores/authStore";

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderPlayground(authenticated = true) {
  useAuthStore.setState({
    user: authenticated
      ? {
          id: "u1",
          email: "alice@example.com",
          full_name: "Alice",
          is_active: true,
          settings_json: { theme: "dark" },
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
      <MemoryRouter initialEntries={["/playground"]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>,
  );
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

describe("Milestone 3.3 Retrieval Playground UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("redirects unauthenticated users to login", async () => {
    renderPlayground(false);
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("runs hybrid search and renders ranked results with provenance and latency", async () => {
    const user = userEvent.setup();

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
              document_count: 3,
              created_at: "2026-12-24T00:00:00Z",
              updated_at: "2026-12-24T00:00:00Z",
            },
          ],
          total: 1,
        });
      }
      if (url.endsWith("/knowledge-bases/kb-1/search") && init?.method === "POST") {
        return jsonResponse({
          query: "hybrid ranking",
          strategy: "hybrid",
          result_count: 1,
          latency_ms: 14.2,
          metadata: { dense_candidates: 1, keyword_candidates: 1 },
          results: [
            {
              chunk_id: "c-1",
              document_id: "d-1",
              knowledge_base_id: "kb-1",
              chunk_index: 2,
              content: "RRF merges dense and keyword rankings deterministically.",
              score: 0.0327,
              distance: null,
              source_filename: "retrieval_spec.pdf",
              page_number: 5,
              section_heading: "Fusion",
              token_count: 11,
              retrieval_method: "hybrid",
              metadata: { strategy_ranks: { dense: 1, keyword: 1 } },
            },
          ],
        });
      }
      return jsonResponse({}, 404);
    });

    renderPlayground();
    expect(await screen.findByText(/Engineering Docs/)).toBeInTheDocument();

    await user.type(screen.getByLabelText("Search query"), "hybrid ranking");
    await user.click(screen.getByRole("button", { name: /run search/i }));

    expect(
      await screen.findByText("RRF merges dense and keyword rankings deterministically."),
    ).toBeInTheDocument();
    expect(screen.getByText("retrieval_spec.pdf")).toBeInTheDocument();
    expect(screen.getByText("Page 5")).toBeInTheDocument();
    expect(screen.getByText(/dense #1 · keyword #1/)).toBeInTheDocument();
    expect(screen.getByText("14.2 ms")).toBeInTheDocument();
  });

  it("displays empty and error states cleanly", async () => {
    const user = userEvent.setup();
    let shouldFail = false;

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
              document_count: 1,
              created_at: "2026-12-24T00:00:00Z",
              updated_at: "2026-12-24T00:00:00Z",
            },
          ],
          total: 1,
        });
      }
      if (url.endsWith("/knowledge-bases/kb-1/search") && init?.method === "POST") {
        if (shouldFail) {
          return jsonResponse({ error: { message: "Embedding provider unavailable." } }, 503);
        }
        return jsonResponse({
          query: "none",
          strategy: "keyword",
          result_count: 0,
          latency_ms: 3.1,
          metadata: {},
          results: [],
        });
      }
      return jsonResponse({}, 404);
    });

    renderPlayground();
    await screen.findByText(/Engineering Docs/);
    await user.click(screen.getByRole("button", { name: "Keyword" }));
    await user.type(screen.getByLabelText("Search query"), "none");
    await user.click(screen.getByRole("button", { name: /run search/i }));

    expect(await screen.findByText("No matching chunks found")).toBeInTheDocument();

    shouldFail = true;
    await user.click(screen.getByRole("button", { name: /run search/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Embedding provider unavailable.");
  });
});
