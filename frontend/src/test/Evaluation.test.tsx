import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../app/App";
import { ToastViewport } from "../components/ToastViewport";
import { useAuthStore } from "../stores/authStore";
import { useToastStore } from "../stores/toastStore";

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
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

function renderEvaluation() {
  useAuthStore.setState({
    user: {
      id: "u1",
      email: "alice@example.com",
      full_name: "Alice",
      is_active: true,
      settings_json: { theme: "dark" },
      created_at: "2026-12-24T00:00:00Z",
    },
    accessToken: "token",
    refreshToken: "refresh",
    initialized: true,
  });

  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/evaluation"]}>
        <AppRoutes />
        <ToastViewport />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Phase 6 Evaluation Dashboard UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useToastStore.setState({ toasts: [] });
  });

  it("renders honest empty states when no datasets or runs exist", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) return mockHealth();
      if (url.endsWith("/knowledge-bases")) return jsonResponse({ items: [], total: 0 });
      if (url.endsWith("/evaluations/overview")) {
        return jsonResponse({
          total_datasets: 0,
          total_runs: 0,
          completed_runs: 0,
          failed_runs: 0,
          active_runs: 0,
          latest_run: null,
        });
      }
      if (url.includes("/evaluations/datasets")) {
        return jsonResponse({ items: [], total: 0, page: 1, page_size: 50, has_more: false });
      }
      if (url.includes("/evaluations/runs")) {
        return jsonResponse({ items: [], total: 0, page: 1, page_size: 20, has_more: false });
      }
      return jsonResponse({}, 404);
    });

    renderEvaluation();
    expect(
      await screen.findByText(/No completed evaluation runs yet/i, undefined, { timeout: 5000 }),
    ).toBeInTheDocument();
    expect(screen.getByText(/No evaluation datasets yet/i)).toBeInTheDocument();
    expect(screen.getByText(/No evaluation runs recorded yet/i)).toBeInTheDocument();
  });

  it("displays persisted run metrics and opens run confirmation before executing", async () => {
    const user = userEvent.setup();
    let startedRun = false;

    const sampleDataset = {
      id: "ds-1",
      owner_id: "u1",
      knowledge_base_id: "kb-1",
      name: "Golden Set",
      description: null,
      case_count: 2,
      created_at: "2026-12-24T00:00:00Z",
      updated_at: "2026-12-24T00:00:00Z",
    };

    const sampleRun = {
      id: "run-1",
      dataset_id: "ds-1",
      owner_id: "u1",
      knowledge_base_id: "kb-1",
      strategy: "hybrid",
      top_k: 5,
      reranker_enabled: false,
      llm_provider: null,
      status: "completed",
      config_json: {},
      metrics_json: {
        doc_precision_at_k: { count: 2, mean: 0.6, min: 0.4, max: 0.8, median: 0.6 },
        doc_recall_at_k: { count: 2, mean: 0.9, min: 0.8, max: 1.0, median: 0.9 },
        doc_mrr: { count: 2, mean: 0.75, min: 0.5, max: 1.0, median: 0.75 },
        doc_hit_rate_at_k: { count: 2, mean: 1.0, min: 1.0, max: 1.0, median: 1.0 },
        doc_ndcg_at_k: { count: 2, mean: 0.82, min: 0.64, max: 1.0, median: 0.82 },
        citation_coverage: { count: 0, mean: null, min: null, max: null, median: null },
      },
      total_cases: 2,
      completed_cases: 2,
      failed_cases: 0,
      error_message: null,
      started_at: "2026-12-24T00:00:00Z",
      completed_at: "2026-12-24T00:00:01Z",
      created_at: "2026-12-24T00:00:00Z",
      updated_at: "2026-12-24T00:00:01Z",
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
      if (url.endsWith("/evaluations/overview")) {
        return jsonResponse({
          total_datasets: 1,
          total_runs: 1,
          completed_runs: 1,
          failed_runs: 0,
          active_runs: 0,
          latest_run: sampleRun,
        });
      }
      if (url.endsWith("/evaluations/datasets/ds-1")) {
        return jsonResponse({ dataset: sampleDataset, cases: [], total_cases: 2 });
      }
      if (url.includes("/evaluations/datasets")) {
        return jsonResponse({
          items: [sampleDataset],
          total: 1,
          page: 1,
          page_size: 50,
          has_more: false,
        });
      }
      if (url.endsWith("/evaluations/runs") && init?.method === "POST") {
        startedRun = true;
        return jsonResponse(sampleRun, 202);
      }
      if (url.includes("/evaluations/runs/run-1/results")) {
        return jsonResponse({
          items: [
            {
              id: "res-1",
              run_id: "run-1",
              item_id: "item-1",
              retrieved_chunk_ids_json: ["c1"],
              retrieved_document_ids_json: ["d1"],
              precision_at_k: 0.6,
              recall_at_k: 0.9,
              reciprocal_rank: 0.75,
              hit_at_k: 1.0,
              ndcg_at_k: 0.82,
              citation_coverage: null,
              faithfulness_score: null,
              faithfulness_method: "none",
              chunk_metrics_json: {},
              answer_metrics_json: {},
              retrieval_latency_ms: 12.5,
              generation_latency_ms: null,
              answer_text: null,
              error_message: null,
              created_at: "2026-12-24T00:00:01Z",
            },
          ],
          total: 1,
          page: 1,
          page_size: 50,
          has_more: false,
        });
      }
      if (url.includes("/evaluations/runs")) {
        return jsonResponse({
          items: [sampleRun],
          total: 1,
          page: 1,
          page_size: 20,
          has_more: false,
        });
      }
      return jsonResponse({}, 404);
    });

    renderEvaluation();
    expect(await screen.findByText("0.600")).toBeInTheDocument();
    expect(screen.getByText("0.900")).toBeInTheDocument();
    expect(screen.getAllByText("0.750").length).toBeGreaterThanOrEqual(1);

    await user.click(screen.getByRole("button", { name: "Start evaluation run" }));
    expect(await screen.findByRole("dialog")).toHaveTextContent("Start evaluation run?");
    await user.click(screen.getByRole("button", { name: "Run evaluation" }));
    expect(await screen.findByText(/Per-case results/i)).toBeInTheDocument();
    expect(startedRun).toBe(true);
  });
});
