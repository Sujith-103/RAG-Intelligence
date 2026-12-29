import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../app/App";
import { useAuthStore } from "../stores/authStore";
import { useThemeStore } from "../stores/themeStore";

function renderApp(initialPath = "/") {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[initialPath]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Phase 1 frontend auth, routing, and theme", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useAuthStore.setState({
      user: null,
      accessToken: null,
      refreshToken: null,
      initialized: true,
    });
    useThemeStore.getState().setMode("dark");
  });

  it("redirects unauthenticated users from protected dashboard to login", async () => {
    renderApp("/");
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("toggles between dark and light themes and persists to localStorage", async () => {
    const user = userEvent.setup();
    renderApp("/login");

    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    const toggle = screen.getByRole("button", { name: /switch to light theme/i });
    await user.click(toggle);

    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(window.localStorage.getItem("rag_intelligence_theme")).toBe("light");
  });

  it("validates login form and authenticates into dashboard with mocked API", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/auth/login")) {
        return new Response(
          JSON.stringify({
            access_token: "access-token",
            refresh_token: "refresh-token",
            token_type: "bearer",
            expires_in: 1800,
            user: {
              id: "user-1",
              email: "alice@example.com",
              full_name: "Alice Engineer",
              is_active: true,
              settings_json: { theme: "dark", default_top_k: 5 },
              created_at: "2026-12-24T00:00:00Z",
            },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify({
          status: "degraded",
          service: "RAG Intelligence",
          version: "0.1.0",
          environment: "development",
          timestamp: "2026-12-24T00:00:00Z",
          database: {
            status: "down",
            pgvector_available: false,
            latency_ms: 1.2,
            error: "Database is currently unreachable.",
          },
          providers: {
            embedding_provider: "sentence_transformers",
            embedding_model: "BAAI/bge-small-en-v1.5",
            embedding_dim: 384,
            llm_provider: "groq",
            llm_model: "llama-3.3-70b-versatile",
            llm_configured: false,
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });

    renderApp("/login");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("email address and password");

    await user.type(screen.getByLabelText("Email address"), "alice@example.com");
    await user.type(screen.getByLabelText("Password"), "SecurePass99");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByText(/Welcome back, Alice/i)).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText("Offline")).toBeInTheDocument();
    });
    expect(fetchMock).toHaveBeenCalled();
  });

  it("validates register password confirmation mismatch", async () => {
    const user = userEvent.setup();
    renderApp("/register");

    await user.type(screen.getByLabelText("Full name"), "Bob Builder");
    await user.type(screen.getByLabelText("Email address"), "bob@example.com");
    await user.type(screen.getByLabelText("Password"), "SecurePass99");
    await user.type(screen.getByLabelText("Confirm password"), "Different99");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Passwords do not match");
  });
});
