import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../app/App";
import { ToastViewport } from "../components/ToastViewport";
import { useAuthStore } from "../stores/authStore";
import { useToastStore } from "../stores/toastStore";
import type { DocumentItem, KnowledgeBase } from "../types/api";

const MOCK_USER = {
  id: "user-1",
  email: "alice@example.com",
  full_name: "Alice Engineer",
  is_active: true,
  settings_json: { theme: "dark" as const, default_top_k: 5 },
  created_at: "2026-12-24T00:00:00Z",
};

const MOCK_KB: KnowledgeBase = {
  id: "kb-1",
  owner_id: "user-1",
  name: "Engineering Docs",
  description: "Architecture notes and runbooks",
  document_count: 2,
  created_at: "2026-12-24T00:00:00Z",
  updated_at: "2026-12-24T00:00:00Z",
};

const MOCK_DOCS: DocumentItem[] = [
  {
    id: "doc-1",
    knowledge_base_id: "kb-1",
    owner_id: "user-1",
    title: "architecture",
    original_filename: "architecture.pdf",
    source_type: "pdf",
    mime_type: "application/pdf",
    file_size_bytes: 20480,
    page_count: 4,
    chunk_count: 9,
    status: "indexed",
    error_message: null,
    metadata_json: {},
    processed_at: "2026-12-24T01:00:00Z",
    created_at: "2026-12-24T00:30:00Z",
    updated_at: "2026-12-24T01:00:00Z",
  },
  {
    id: "doc-2",
    knowledge_base_id: "kb-1",
    owner_id: "user-1",
    title: "broken-scan",
    original_filename: "broken-scan.pdf",
    source_type: "pdf",
    mime_type: "application/pdf",
    file_size_bytes: 10240,
    page_count: 2,
    chunk_count: 0,
    status: "failed",
    error_message: "No extractable text was found in this document.",
    metadata_json: {},
    processed_at: null,
    created_at: "2026-12-24T00:40:00Z",
    updated_at: "2026-12-24T00:41:00Z",
  },
];

function renderAt(initialPath: string, authenticated = true) {
  useAuthStore.setState({
    user: authenticated ? MOCK_USER : null,
    accessToken: authenticated ? "token-123" : null,
    refreshToken: authenticated ? "refresh-123" : null,
    initialized: true,
  });

  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[initialPath]}>
        <AppRoutes />
        <ToastViewport />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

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

describe("Milestone 2.4 Knowledge Base & Document Management UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useToastStore.setState({ toasts: [] });
  });

  it("redirects unauthenticated users accessing /knowledge-base to login", async () => {
    renderAt("/knowledge-base", false);
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("renders empty state and creates a knowledge base", async () => {
    const user = userEvent.setup();
    let kbs: KnowledgeBase[] = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/health")) return mockHealth();
      if (url.endsWith("/knowledge-bases") && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as { name: string; description: string | null };
        const created: KnowledgeBase = {
          ...MOCK_KB,
          id: "kb-new",
          name: body.name,
          description: body.description,
          document_count: 0,
        };
        kbs = [created];
        return jsonResponse(created, 201);
      }
      if (url.endsWith("/knowledge-bases")) {
        return jsonResponse({ items: kbs, total: kbs.length });
      }
      return jsonResponse({ error: { message: "Not found" } }, 404);
    });

    renderAt("/knowledge-base");
    expect(await screen.findByText("No knowledge bases yet")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /create knowledge base/i }));
    await user.type(screen.getByLabelText("Name"), "Research Notes");
    await user.type(screen.getByLabelText("Description (optional)"), "Papers and summaries");
    await user.click(screen.getByRole("button", { name: "Create" }));

    expect(await screen.findByText("Research Notes")).toBeInTheDocument();
    expect(screen.getByText("0 docs")).toBeInTheDocument();
  });

  it("shows API error state on knowledge base list failure", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) return mockHealth();
      return jsonResponse({ error: { message: "Database unavailable" } }, 503);
    });

    renderAt("/knowledge-base");
    expect(await screen.findByText("Failed to load knowledge bases")).toBeInTheDocument();
    expect(screen.getByText("Database unavailable")).toBeInTheDocument();
  });

  it("lists documents with statuses, supports retry, and confirms delete", async () => {
    const user = userEvent.setup();
    let docs = [...MOCK_DOCS];
    let retriedId: string | null = null;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/health")) return mockHealth();
      if (url.endsWith("/knowledge-bases/kb-1")) return jsonResponse(MOCK_KB);
      if (url.includes("/knowledge-bases/kb-1/documents")) {
        return jsonResponse({
          items: docs,
          total: docs.length,
          page: 1,
          page_size: 10,
          has_more: false,
        });
      }
      if (url.endsWith("/documents/doc-2/retry") && init?.method === "POST") {
        retriedId = "doc-2";
        docs = docs.map((d) =>
          d.id === "doc-2" ? { ...d, status: "pending", error_message: null } : d,
        );
        return jsonResponse({ document: docs[1], job_dispatched: true }, 202);
      }
      if (url.endsWith("/documents/doc-1") && init?.method === "DELETE") {
        docs = docs.filter((d) => d.id !== "doc-1");
        return new Response(null, { status: 204 });
      }
      return jsonResponse({}, 404);
    });

    renderAt("/knowledge-base/kb-1");
    expect(await screen.findByText("architecture.pdf")).toBeInTheDocument();
    expect(screen.getByText("broken-scan.pdf")).toBeInTheDocument();
    expect(screen.getByText("4 pages")).toBeInTheDocument();
    expect(screen.getByText("9 chunks")).toBeInTheDocument();
    expect(screen.getByText("No extractable text was found in this document.")).toBeInTheDocument();

    // Retry failed doc
    await user.click(screen.getByRole("button", { name: /retry processing broken-scan\.pdf/i }));
    await waitFor(() => {
      expect(retriedId).toBe("doc-2");
    });

    // Delete doc with confirmation dialog
    await user.click(screen.getByRole("button", { name: /^delete architecture\.pdf$/i }));
    expect(await screen.findByRole("dialog")).toHaveTextContent('Delete "architecture.pdf"?');
    await user.click(screen.getByRole("button", { name: "Delete document" }));

    await waitFor(() => {
      expect(screen.queryByText("architecture.pdf")).not.toBeInTheDocument();
    });
  });

  it("rejects unsupported file extensions client-side and handles upload responses via XHR", async () => {
    const user = userEvent.setup({ applyAccept: false });

    // Mock XMLHttpRequest for deterministic upload progress + success/failure testing.
    class FakeXHR {
      upload: { onprogress?: (e: ProgressEvent) => void } = {};
      onload: (() => void) | null = null;
      onerror: (() => void) | null = null;
      status = 202;
      responseText = "";
      open = vi.fn();
      setRequestHeader = vi.fn();
      send = vi.fn((formData: FormData) => {
        const file = formData.get("file") as File;
        this.upload.onprogress?.({
          lengthComputable: true,
          loaded: 50,
          total: 100,
        } as ProgressEvent);
        if (file.name === "fail.txt") {
          this.status = 409;
          this.responseText = JSON.stringify({
            error: { message: "This document already exists in the selected knowledge base." },
          });
        } else {
          this.status = 202;
          this.responseText = JSON.stringify({
            document: { ...MOCK_DOCS[0], id: "doc-new", original_filename: file.name },
            job_dispatched: true,
          });
        }
        this.onload?.();
      });
    }
    vi.stubGlobal("XMLHttpRequest", FakeXHR);

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) return mockHealth();
      if (url.endsWith("/knowledge-bases/kb-1")) return jsonResponse(MOCK_KB);
      if (url.includes("/knowledge-bases/kb-1/documents")) {
        return jsonResponse({ items: [], total: 0, page: 1, page_size: 10, has_more: false });
      }
      return jsonResponse({}, 404);
    });

    renderAt("/knowledge-base/kb-1");
    await screen.findByText("Engineering Docs");

    const input = screen.getByLabelText("Upload document file");

    // 1. Unsupported extension rejected without uploading.
    const badFile = new File(["binary"], "malware.exe", { type: "application/octet-stream" });
    await user.upload(input, badFile);
    expect(await screen.findByText(/Unsupported file type/i)).toBeInTheDocument();

    // 2. Duplicate upload server error surfaced
    const dupFile = new File(["dup"], "fail.txt", { type: "text/plain" });
    await user.upload(input, dupFile);
    expect(
      await screen.findByText("This document already exists in the selected knowledge base."),
    ).toBeInTheDocument();

    // 3. Valid Markdown upload succeeds
    const goodFile = new File(["# Hello\n\nWorld"], "guide.md", { type: "text/markdown" });
    await user.upload(input, goodFile);
    expect(await screen.findByText(/Indexed \(9 chunks\)/i)).toBeInTheDocument();

    vi.unstubAllGlobals();
  });
});
