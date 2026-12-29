import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, api } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import type { TokenResponse, UserProfile } from "../types/api";

const MOCK_USER: UserProfile = {
  id: "user-1",
  email: "alice@example.com",
  full_name: "Alice Engineer",
  is_active: true,
  settings_json: { theme: "dark", default_top_k: 5 },
  created_at: "2026-12-28T00:00:00Z",
};

const REFRESHED_SESSION: TokenResponse = {
  access_token: "access-new",
  refresh_token: "refresh-new",
  token_type: "bearer",
  expires_in: 1800,
  user: MOCK_USER,
};

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Single-flight silent 401 token refresh", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
    useAuthStore.setState({
      user: MOCK_USER,
      accessToken: "access-old",
      refreshToken: "refresh-old",
      initialized: true,
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("deduplicates concurrent 401 refreshes and retries all requests with the new token", async () => {
    let refreshCalls = 0;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const auth = new Headers(init?.headers).get("Authorization");

      if (url.endsWith("/auth/refresh")) {
        refreshCalls += 1;
        await new Promise((resolve) => setTimeout(resolve, 15));
        return jsonResponse(REFRESHED_SESSION, 200);
      }

      if (auth !== "Bearer access-new") {
        return jsonResponse({ error: { code: "invalid_token", message: "Expired." } }, 401);
      }

      if (url.endsWith("/knowledge-bases")) {
        return jsonResponse({ items: [], total: 0 });
      }
      if (url.includes("/evaluations/overview")) {
        return jsonResponse({
          total_datasets: 0,
          total_runs: 0,
          completed_runs: 0,
          failed_runs: 0,
          active_runs: 0,
          latest_run: null,
        });
      }
      if (url.includes("/conversations")) {
        return jsonResponse({ items: [], total: 0, page: 1, page_size: 50, has_more: false });
      }
      return jsonResponse({}, 404);
    });

    const [kbs, overview, convs] = await Promise.all([
      api.listKnowledgeBases("access-old"),
      api.getEvaluationOverview("access-old"),
      api.listConversations("access-old"),
    ]);

    expect(refreshCalls).toBe(1);
    expect(kbs.total).toBe(0);
    expect(overview.total_datasets).toBe(0);
    expect(convs.total).toBe(0);
    expect(useAuthStore.getState().accessToken).toBe("access-new");
    expect(useAuthStore.getState().refreshToken).toBe("refresh-new");
  });

  it("clears the session when the refresh token is also expired or rejected", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/auth/refresh")) {
        return jsonResponse({ error: { code: "invalid_token", message: "Refresh expired." } }, 401);
      }
      return jsonResponse({ error: { code: "invalid_token", message: "Access expired." } }, 401);
    });

    await expect(api.listKnowledgeBases("access-old")).rejects.toBeInstanceOf(ApiError);
    expect(useAuthStore.getState().accessToken).toBeNull();
    expect(useAuthStore.getState().refreshToken).toBeNull();
    expect(useAuthStore.getState().user).toBeNull();
  });

  it("never triggers refresh on /auth/login 401 failures", async () => {
    let refreshCalls = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      if (String(input).endsWith("/auth/refresh")) {
        refreshCalls += 1;
      }
      return jsonResponse({ error: { code: "invalid_credentials", message: "Wrong password." } }, 401);
    });

    await expect(
      api.login({ email: "alice@example.com", password: "wrong" }),
    ).rejects.toThrow("Wrong password.");
    expect(refreshCalls).toBe(0);
  });

  it("retries streamConversationMessage once on initial 401 and yields streamed tokens", async () => {
    let refreshCalls = 0;
    const tokens: string[] = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const auth = new Headers(init?.headers).get("Authorization");
      if (url.endsWith("/auth/refresh")) {
        refreshCalls += 1;
        return jsonResponse(REFRESHED_SESSION, 200);
      }
      if (auth !== "Bearer access-new") {
        return jsonResponse({ error: { code: "invalid_token", message: "Expired." } }, 401);
      }
      const sseBody = 'event: token\ndata: {"text":"Hello"}\n\nevent: token\ndata: {"text":"!"}\n\n';
      return new Response(sseBody, {
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
      });
    });

    await api.streamConversationMessage(
      "access-old",
      "conv-1",
      { question: "Hi?" },
      { onToken: (t) => tokens.push(t) },
    );

    expect(refreshCalls).toBe(1);
    expect(tokens.join("")).toBe("Hello!");
    expect(useAuthStore.getState().accessToken).toBe("access-new");
  });
});
