import type {
  AnswerMode,
  ApiErrorPayload,
  ChatTurnResponse,
  Conversation,
  ConversationDetailResponse,
  ConversationListResponse,
  DocumentChunkListResponse,
  DocumentItem,
  DocumentListResponse,
  DocumentSourceType,
  DocumentStatus,
  DocumentStatusResponse,
  DocumentUploadResponse,
  EvaluationCase,
  EvaluationDataset,
  EvaluationDatasetDetailResponse,
  EvaluationDatasetListResponse,
  EvaluationOverviewResponse,
  EvaluationResultListResponse,
  EvaluationRun,
  EvaluationRunCreatePayload,
  EvaluationRunListResponse,
  HealthResponse,
  KnowledgeBase,
  KnowledgeBaseListResponse,
  KnowledgeBasePayload,
  MemoryStatusResponse,
  RetrievalResponse,
  RetrievalStrategy,
  SearchRequest,
  StreamCitationEvent,
  StreamStartEvent,
  TokenResponse,
  UserProfile,
  UserSettings,
} from "../types/api";

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
const API_V1 = `${API_BASE}/api/v1`;

export class ApiError extends Error {
  status: number;
  code: string;
  details?: unknown;

  constructor(message: string, status: number, code = "api_error", details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export interface AuthRefreshHandler {
  getRefreshToken: () => string | null;
  onSessionRefreshed: (payload: TokenResponse) => void;
  onAuthExpired: () => void;
}

let authRefreshHandler: AuthRefreshHandler | null = null;
let inFlightRefresh: Promise<string | null> | null = null;

const NON_REFRESHABLE_PATHS = new Set([
  "/auth/login",
  "/auth/register",
  "/auth/refresh",
  "/auth/logout",
]);

/** Register a single-flight refresh-token callback wired by the auth store. */
export function configureAuthRefresh(handler: AuthRefreshHandler | null): void {
  authRefreshHandler = handler;
  inFlightRefresh = null;
}

async function tryRefreshAccessToken(): Promise<string | null> {
  if (!authRefreshHandler) return null;
  const refreshToken = authRefreshHandler.getRefreshToken();
  if (!refreshToken) return null;

  if (!inFlightRefresh) {
    const handler = authRefreshHandler;
    inFlightRefresh = (async () => {
      try {
        const refreshed = await request<TokenResponse>("/auth/refresh", {
          method: "POST",
          body: JSON.stringify({ refresh_token: refreshToken }),
        });
        handler.onSessionRefreshed(refreshed);
        return refreshed.access_token;
      } catch {
        handler.onAuthExpired();
        return null;
      } finally {
        inFlightRefresh = null;
      }
    })();
  }
  return inFlightRefresh;
}

function shouldAttemptRefresh(path: string, status: number, token?: string | null): boolean {
  return (
    status === 401 &&
    Boolean(token) &&
    Boolean(authRefreshHandler?.getRefreshToken()) &&
    !NON_REFRESHABLE_PATHS.has(path)
  );
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null,
  retried = false,
): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  let response: Response;
  try {
    response = await fetch(`${API_V1}${path}`, { ...options, headers });
  } catch {
    throw new ApiError(
      "Unable to reach the backend API. Confirm FastAPI is running on port 8000.",
      0,
      "network_error",
    );
  }

  if (!response.ok) {
    if (!retried && shouldAttemptRefresh(path, response.status, token)) {
      const nextToken = await tryRefreshAccessToken();
      if (nextToken) {
        return request<T>(path, options, nextToken, true);
      }
    }
    let payload: ApiErrorPayload | null = null;
    try {
      payload = (await response.json()) as ApiErrorPayload;
    } catch {
      payload = null;
    }
    const message =
      payload?.error?.message || `Request failed with status ${response.status}.`;
    const code = payload?.error?.code || `http_${response.status}`;
    throw new ApiError(message, response.status, code, payload?.error?.details);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export interface ListDocumentsParams {
  status?: DocumentStatus;
  source_type?: DocumentSourceType;
  search?: string;
  page?: number;
  page_size?: number;
}

function buildQuery(params: Record<string, string | number | undefined>): string {
  const searchParams = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") {
      searchParams.set(key, String(value));
    }
  }
  const qs = searchParams.toString();
  return qs ? `?${qs}` : "";
}

export const api = {
  getHealth: () => request<HealthResponse>("/health"),

  register: (body: { email: string; full_name: string; password: string }) =>
    request<TokenResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  login: (body: { email: string; password: string }) =>
    request<TokenResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  refresh: (refreshToken: string) =>
    request<TokenResponse>("/auth/refresh", {
      method: "POST",
      body: JSON.stringify({ refresh_token: refreshToken }),
    }),

  logout: (accessToken: string, refreshToken?: string | null) =>
    request<{ message: string }>(
      "/auth/logout",
      {
        method: "POST",
        body: JSON.stringify(refreshToken ? { refresh_token: refreshToken } : {}),
      },
      accessToken,
    ),

  getMe: (accessToken: string) => request<UserProfile>("/auth/me", {}, accessToken),

  updateSettings: (accessToken: string, body: UserSettings) =>
    request<UserProfile>(
      "/auth/me/settings",
      {
        method: "PATCH",
        body: JSON.stringify(body),
      },
      accessToken,
    ),

  // Knowledge bases
  listKnowledgeBases: (accessToken: string) =>
    request<KnowledgeBaseListResponse>("/knowledge-bases", {}, accessToken),

  getKnowledgeBase: (accessToken: string, kbId: string) =>
    request<KnowledgeBase>(`/knowledge-bases/${kbId}`, {}, accessToken),

  createKnowledgeBase: (accessToken: string, body: KnowledgeBasePayload) =>
    request<KnowledgeBase>(
      "/knowledge-bases",
      {
        method: "POST",
        body: JSON.stringify(body),
      },
      accessToken,
    ),

  updateKnowledgeBase: (accessToken: string, kbId: string, body: Partial<KnowledgeBasePayload>) =>
    request<KnowledgeBase>(
      `/knowledge-bases/${kbId}`,
      {
        method: "PATCH",
        body: JSON.stringify(body),
      },
      accessToken,
    ),

  deleteKnowledgeBase: (accessToken: string, kbId: string) =>
    request<void>(`/knowledge-bases/${kbId}`, { method: "DELETE" }, accessToken),

  // Documents
  listDocuments: (accessToken: string, kbId: string, params: ListDocumentsParams = {}) =>
    request<DocumentListResponse>(
      `/knowledge-bases/${kbId}/documents${buildQuery({
        status: params.status,
        source_type: params.source_type,
        search: params.search,
        page: params.page,
        page_size: params.page_size,
      })}`,
      {},
      accessToken,
    ),

  getDocument: (accessToken: string, docId: string) =>
    request<DocumentItem>(`/documents/${docId}`, {}, accessToken),

  getDocumentStatus: (accessToken: string, docId: string) =>
    request<DocumentStatusResponse>(`/documents/${docId}/status`, {}, accessToken),

  listDocumentChunks: (accessToken: string, docId: string, page = 1, pageSize = 20) =>
    request<DocumentChunkListResponse>(
      `/documents/${docId}/chunks${buildQuery({ page, page_size: pageSize })}`,
      {},
      accessToken,
    ),

  retryDocument: (accessToken: string, docId: string) =>
    request<DocumentUploadResponse>(
      `/documents/${docId}/retry`,
      { method: "POST" },
      accessToken,
    ),

  deleteDocument: (accessToken: string, docId: string) =>
    request<void>(`/documents/${docId}`, { method: "DELETE" }, accessToken),

  // Retrieval (Phase 3)
  searchKnowledgeBase: (accessToken: string, kbId: string, body: SearchRequest) =>
    request<RetrievalResponse>(
      `/knowledge-bases/${kbId}/search`,
      {
        method: "POST",
        body: JSON.stringify(body),
      },
      accessToken,
    ),

  // Conversations & Chat (Phase 4)
  listConversations: (accessToken: string, page = 1, pageSize = 50) =>
    request<ConversationListResponse>(
      `/conversations${buildQuery({ page, page_size: pageSize })}`,
      {},
      accessToken,
    ),

  createConversation: (accessToken: string, knowledgeBaseId: string, title?: string) =>
    request<Conversation>(
      "/conversations",
      {
        method: "POST",
        body: JSON.stringify({
          knowledge_base_id: knowledgeBaseId,
          ...(title ? { title } : {}),
        }),
      },
      accessToken,
    ),

  getConversation: (accessToken: string, conversationId: string) =>
    request<ConversationDetailResponse>(`/conversations/${conversationId}`, {}, accessToken),

  updateConversation: (
    accessToken: string,
    conversationId: string,
    body: { title?: string; is_archived?: boolean; knowledge_base_id?: string },
  ) =>
    request<Conversation>(
      `/conversations/${conversationId}`,
      {
        method: "PATCH",
        body: JSON.stringify(body),
      },
      accessToken,
    ),

  deleteConversation: (accessToken: string, conversationId: string) =>
    request<void>(`/conversations/${conversationId}`, { method: "DELETE" }, accessToken),

  sendMessage: (
    accessToken: string,
    conversationId: string,
    body: {
      question: string;
      strategy?: RetrievalStrategy;
      answer_mode?: AnswerMode;
      top_k?: number;
      knowledge_base_id?: string;
      document_ids?: string[];
      rerank?: boolean;
      mmr_diversity?: boolean;
    },
  ) =>
    request<ChatTurnResponse>(
      `/conversations/${conversationId}/messages`,
      {
        method: "POST",
        body: JSON.stringify(body),
      },
      accessToken,
    ),

  // Conversation memory (Phase 5)
  getConversationMemory: (accessToken: string, conversationId: string) =>
    request<MemoryStatusResponse>(`/conversations/${conversationId}/memory`, {}, accessToken),

  summarizeConversationMemory: (accessToken: string, conversationId: string, force = false) =>
    request<MemoryStatusResponse>(
      `/conversations/${conversationId}/memory/summarize${force ? "?force=true" : ""}`,
      { method: "POST" },
      accessToken,
    ),

  clearConversationMemory: (accessToken: string, conversationId: string) =>
    request<MemoryStatusResponse>(
      `/conversations/${conversationId}/memory`,
      { method: "DELETE" },
      accessToken,
    ),

  /** Stream a grounded RAG turn over Server-Sent Events (POST text/event-stream). */
  streamConversationMessage: async (
    accessToken: string,
    conversationId: string,
    body: {
      question: string;
      strategy?: RetrievalStrategy;
      answer_mode?: AnswerMode;
      top_k?: number;
      knowledge_base_id?: string;
      document_ids?: string[];
      rerank?: boolean;
      mmr_diversity?: boolean;
    },
    handlers: {
      onStart?: (event: StreamStartEvent) => void;
      onToken?: (text: string) => void;
      onCitation?: (citation: StreamCitationEvent) => void;
      onComplete?: (turn: ChatTurnResponse) => void;
      onError?: (code: string, message: string) => void;
    },
    signal?: AbortSignal,
    retried = false,
  ): Promise<void> => {
    const streamPath = `/conversations/${conversationId}/messages/stream`;
    const response = await fetch(`${API_V1}${streamPath}`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${accessToken}`,
        Accept: "text/event-stream",
      },
      body: JSON.stringify(body),
      signal,
    });

    if (!response.ok) {
      if (!retried && shouldAttemptRefresh(streamPath, response.status, accessToken)) {
        const nextToken = await tryRefreshAccessToken();
        if (nextToken) {
          return api.streamConversationMessage(
            nextToken,
            conversationId,
            body,
            handlers,
            signal,
            true,
          );
        }
      }
      let payload: ApiErrorPayload | null = null;
      try {
        payload = (await response.json()) as ApiErrorPayload;
      } catch {
        payload = null;
      }
      throw new ApiError(
        payload?.error?.message || `Streaming request failed with status ${response.status}.`,
        response.status,
        payload?.error?.code || `http_${response.status}`,
      );
    }

    if (!response.body) {
      throw new ApiError("Streaming response body is unavailable.", 0, "stream_unavailable");
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";

    const dispatchBlock = (block: string) => {
      const trimmed = block.trim();
      if (!trimmed) return;
      let eventName = "";
      let dataRaw = "";
      for (const line of trimmed.split(/\r?\n/)) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataRaw += (dataRaw ? "\n" : "") + line.slice(5).trim();
        }
      }
      if (!eventName || !dataRaw) return;
      let parsed: Record<string, unknown>;
      try {
        parsed = JSON.parse(dataRaw) as Record<string, unknown>;
      } catch {
        handlers.onError?.("stream_parse_error", "Received malformed streaming event.");
        return;
      }

      if (eventName === "message_start") {
        handlers.onStart?.(parsed as unknown as StreamStartEvent);
      } else if (eventName === "token" && typeof parsed.text === "string") {
        handlers.onToken?.(parsed.text);
      } else if (eventName === "citation") {
        handlers.onCitation?.(parsed as unknown as StreamCitationEvent);
      } else if (eventName === "message_complete") {
        handlers.onComplete?.(parsed as unknown as ChatTurnResponse);
      } else if (eventName === "error") {
        handlers.onError?.(
          typeof parsed.code === "string" ? parsed.code : "stream_error",
          typeof parsed.message === "string" ? parsed.message : "Streaming failed.",
        );
      }
    };

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split(/\r?\n\r?\n/);
      buffer = parts.pop() ?? "";
      for (const part of parts) {
        dispatchBlock(part);
      }
    }
    if (buffer.trim()) {
      dispatchBlock(buffer);
    }
  },

  /** Upload a file using XMLHttpRequest so callers receive real upload progress events. */
  uploadDocument: (
    accessToken: string,
    kbId: string,
    file: File,
    onProgress?: (percent: number) => void,
    retried = false,
  ): Promise<DocumentUploadResponse> =>
    new Promise((resolve, reject) => {
      const uploadPath = `/knowledge-bases/${kbId}/documents`;
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${API_V1}${uploadPath}`);
      xhr.setRequestHeader("Authorization", `Bearer ${accessToken}`);

      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && onProgress) {
          onProgress(Math.min(100, Math.round((event.loaded / event.total) * 100)));
        }
      };

      xhr.onerror = () => {
        reject(
          new ApiError(
            "Network error while uploading the file. Check that the backend API is reachable.",
            0,
            "network_error",
          ),
        );
      };

      xhr.onload = () => {
        if (!retried && shouldAttemptRefresh(uploadPath, xhr.status, accessToken)) {
          void tryRefreshAccessToken().then((nextToken) => {
            if (nextToken) {
              api.uploadDocument(nextToken, kbId, file, onProgress, true).then(resolve, reject);
              return;
            }
            let parsed: unknown = null;
            try {
              parsed = xhr.responseText ? JSON.parse(xhr.responseText) : null;
            } catch {
              parsed = null;
            }
            const payload = parsed as ApiErrorPayload | null;
            reject(
              new ApiError(
                payload?.error?.message || `Upload failed with status ${xhr.status}.`,
                xhr.status,
                payload?.error?.code || `http_${xhr.status}`,
                payload?.error?.details,
              ),
            );
          });
          return;
        }

        let parsed: unknown = null;
        try {
          parsed = xhr.responseText ? JSON.parse(xhr.responseText) : null;
        } catch {
          parsed = null;
        }

        if (xhr.status >= 200 && xhr.status < 300 && parsed) {
          onProgress?.(100);
          resolve(parsed as DocumentUploadResponse);
          return;
        }

        const payload = parsed as ApiErrorPayload | null;
        reject(
          new ApiError(
            payload?.error?.message || `Upload failed with status ${xhr.status}.`,
            xhr.status,
            payload?.error?.code || `http_${xhr.status}`,
            payload?.error?.details,
          ),
        );
      };

      const formData = new FormData();
      formData.append("file", file);
      xhr.send(formData);
    }),

  // Evaluation & Benchmarking (Phase 6)
  getEvaluationOverview: (accessToken: string) =>
    request<EvaluationOverviewResponse>("/evaluations/overview", {}, accessToken),

  listEvaluationDatasets: (accessToken: string, page = 1, pageSize = 50) =>
    request<EvaluationDatasetListResponse>(
      `/evaluations/datasets${buildQuery({ page, page_size: pageSize })}`,
      {},
      accessToken,
    ),

  getEvaluationDataset: (accessToken: string, datasetId: string) =>
    request<EvaluationDatasetDetailResponse>(
      `/evaluations/datasets/${datasetId}`,
      {},
      accessToken,
    ),

  createEvaluationDataset: (
    accessToken: string,
    body: { name: string; description?: string | null; knowledge_base_id?: string | null },
  ) =>
    request<EvaluationDataset>(
      "/evaluations/datasets",
      { method: "POST", body: JSON.stringify(body) },
      accessToken,
    ),

  deleteEvaluationDataset: (accessToken: string, datasetId: string) =>
    request<void>(`/evaluations/datasets/${datasetId}`, { method: "DELETE" }, accessToken),

  addEvaluationCase: (
    accessToken: string,
    datasetId: string,
    body: {
      question: string;
      expected_answer?: string | null;
      expected_document_ids?: string[];
      expected_chunk_ids?: string[];
      expected_source_references?: string[];
      tags?: string[];
    },
  ) =>
    request<EvaluationCase>(
      `/evaluations/datasets/${datasetId}/cases`,
      { method: "POST", body: JSON.stringify(body) },
      accessToken,
    ),

  deleteEvaluationCase: (accessToken: string, datasetId: string, caseId: string) =>
    request<void>(
      `/evaluations/datasets/${datasetId}/cases/${caseId}`,
      { method: "DELETE" },
      accessToken,
    ),

  importEvaluationCases: (
    accessToken: string,
    datasetId: string,
    body: { format: "json" | "jsonl"; content: string },
  ) =>
    request<{ dataset_id: string; imported_count: number; total_cases: number }>(
      `/evaluations/datasets/${datasetId}/import`,
      { method: "POST", body: JSON.stringify(body) },
      accessToken,
    ),

  exportEvaluationCases: async (
    accessToken: string,
    datasetId: string,
    format: "json" | "jsonl" = "json",
    retried = false,
  ): Promise<string> => {
    const exportPath = `/evaluations/datasets/${datasetId}/export?format=${format}`;
    const res = await fetch(`${API_V1}${exportPath}`, {
      headers: { Authorization: `Bearer ${accessToken}` },
    });
    if (!res.ok) {
      if (!retried && shouldAttemptRefresh(exportPath, res.status, accessToken)) {
        const nextToken = await tryRefreshAccessToken();
        if (nextToken) {
          return api.exportEvaluationCases(nextToken, datasetId, format, true);
        }
      }
      throw new ApiError(`Export failed with status ${res.status}.`, res.status);
    }
    return res.text();
  },

  startEvaluationRun: (accessToken: string, body: EvaluationRunCreatePayload) =>
    request<EvaluationRun>(
      "/evaluations/runs",
      { method: "POST", body: JSON.stringify(body) },
      accessToken,
    ),

  listEvaluationRuns: (accessToken: string, page = 1, pageSize = 20) =>
    request<EvaluationRunListResponse>(
      `/evaluations/runs${buildQuery({ page, page_size: pageSize })}`,
      {},
      accessToken,
    ),

  getEvaluationRunResults: (accessToken: string, runId: string, page = 1, pageSize = 50) =>
    request<EvaluationResultListResponse>(
      `/evaluations/runs/${runId}/results${buildQuery({ page, page_size: pageSize })}`,
      {},
      accessToken,
    ),

  cancelEvaluationRun: (accessToken: string, runId: string) =>
    request<EvaluationRun>(
      `/evaluations/runs/${runId}/cancel`,
      { method: "POST" },
      accessToken,
    ),
};
