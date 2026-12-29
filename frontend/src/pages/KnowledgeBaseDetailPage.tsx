import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  Eye,
  FileText,
  RefreshCw,
  RotateCcw,
  Search,
  Trash2,
  UploadCloud,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ChunkPreviewDrawer } from "../components/ChunkPreviewDrawer";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { DocumentStatusBadge } from "../components/DocumentStatusBadge";
import { ApiError, api } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import { useToastStore } from "../stores/toastStore";
import type { DocumentItem, DocumentSourceType, DocumentStatus } from "../types/api";
import { formatFileSize, formatShortDate } from "../utils/format";

const MAX_UPLOAD_MB = 20;
const MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024;
const ALLOWED_EXTENSIONS = [".pdf", ".docx", ".txt", ".md", ".markdown"];
const STATUS_TABS: Array<{ value: "" | DocumentStatus; label: string }> = [
  { value: "", label: "All" },
  { value: "pending", label: "Pending" },
  { value: "processing", label: "Processing" },
  { value: "indexed", label: "Indexed" },
  { value: "failed", label: "Failed" },
];

interface UploadQueueItem {
  id: string;
  filename: string;
  sizeBytes: number;
  progress: number;
  state: "uploading" | "accepted" | "error";
  message?: string;
}

function validateFileClientSide(file: File): string | null {
  const lower = file.name.toLowerCase();
  const hasAllowedExt = ALLOWED_EXTENSIONS.some((ext) => lower.endsWith(ext));
  if (!hasAllowedExt) {
    return "Unsupported file type. Upload PDF, DOCX, TXT, or Markdown (.md) files.";
  }
  if (file.size === 0) {
    return "File is empty.";
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return `File exceeds the ${MAX_UPLOAD_MB} MB upload limit.`;
  }
  return null;
}

export function KnowledgeBaseDetailPage() {
  const { kbId = "" } = useParams<{ kbId: string }>();
  const accessToken = useAuthStore((s) => s.accessToken);
  const pushToast = useToastStore((s) => s.push);
  const queryClient = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [dragActive, setDragActive] = useState(false);
  const [uploads, setUploads] = useState<UploadQueueItem[]>([]);
  const [statusFilter, setStatusFilter] = useState<"" | DocumentStatus>("");
  const [sourceFilter, setSourceFilter] = useState<"" | DocumentSourceType>("");
  const [searchInput, setSearchInput] = useState("");
  const [page, setPage] = useState(1);
  const [deleteTarget, setDeleteTarget] = useState<DocumentItem | null>(null);
  const [previewDoc, setPreviewDoc] = useState<DocumentItem | null>(null);

  const pageSize = 10;

  const kbQuery = useQuery({
    queryKey: ["knowledge-base", kbId],
    queryFn: () => api.getKnowledgeBase(accessToken!, kbId),
    enabled: Boolean(accessToken && kbId),
  });

  const docsQuery = useQuery({
    queryKey: ["documents", kbId, statusFilter, sourceFilter, searchInput.trim(), page],
    queryFn: () =>
      api.listDocuments(accessToken!, kbId, {
        status: statusFilter || undefined,
        source_type: sourceFilter || undefined,
        search: searchInput.trim() || undefined,
        page,
        page_size: pageSize,
      }),
    enabled: Boolean(accessToken && kbId),
    // Poll only while any visible document is still in progress.
    refetchInterval: (query) => {
      const hasActive = query.state.data?.items.some(
        (doc) => doc.status === "pending" || doc.status === "processing",
      );
      return hasActive ? 3000 : false;
    },
  });

  // Invalidate KB summaries when background ingestion transitions active docs to a terminal state.
  const hadActiveDocsRef = useRef(false);
  const hasActiveDocs = Boolean(
    docsQuery.data?.items.some(
      (doc) => doc.status === "pending" || doc.status === "processing",
    ),
  );
  useEffect(() => {
    if (hadActiveDocsRef.current && !hasActiveDocs && kbId) {
      void queryClient.invalidateQueries({ queryKey: ["knowledge-base", kbId] });
      void queryClient.invalidateQueries({ queryKey: ["knowledge-bases"] });
    }
    hadActiveDocsRef.current = hasActiveDocs;
  }, [hasActiveDocs, kbId, queryClient]);

  const retryMutation = useMutation({
    mutationFn: (doc: DocumentItem) => api.retryDocument(accessToken!, doc.id),
    onSuccess: (_res, doc) => {
      void queryClient.invalidateQueries({ queryKey: ["documents", kbId] });
      void queryClient.invalidateQueries({ queryKey: ["knowledge-base", kbId] });
      void queryClient.invalidateQueries({ queryKey: ["knowledge-bases"] });
      pushToast(`Queued retry for "${doc.original_filename || doc.title}".`, "info");
    },
    onError: (err) => {
      pushToast(err instanceof ApiError ? err.message : "Could not retry document.", "error");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (doc: DocumentItem) => api.deleteDocument(accessToken!, doc.id),
    onSuccess: (_data, doc) => {
      void queryClient.invalidateQueries({ queryKey: ["documents", kbId] });
      void queryClient.invalidateQueries({ queryKey: ["knowledge-base", kbId] });
      void queryClient.invalidateQueries({ queryKey: ["knowledge-bases"] });
      if (previewDoc?.id === doc.id) setPreviewDoc(null);
      setDeleteTarget(null);
      pushToast(`Deleted "${doc.original_filename || doc.title}".`, "success");
    },
    onError: (err) => {
      setDeleteTarget(null);
      pushToast(err instanceof ApiError ? err.message : "Failed to delete document.", "error");
    },
  });

  const updateUploadItem = (id: string, patch: Partial<UploadQueueItem>) => {
    setUploads((prev) => prev.map((item) => (item.id === id ? { ...item, ...patch } : item)));
  };

  const handleFilesSelected = async (fileList: FileList | File[]) => {
    if (!accessToken || !kbId) return;
    const files = Array.from(fileList);
    if (files.length === 0) return;

    for (const file of files) {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      const validationError = validateFileClientSide(file);
      if (validationError) {
        setUploads((prev) => [
          {
            id,
            filename: file.name,
            sizeBytes: file.size,
            progress: 0,
            state: "error",
            message: validationError,
          },
          ...prev,
        ]);
        continue;
      }

      setUploads((prev) => [
        {
          id,
          filename: file.name,
          sizeBytes: file.size,
          progress: 0,
          state: "uploading",
        },
        ...prev,
      ]);

      try {
        const res = await api.uploadDocument(accessToken, kbId, file, (percent) => {
          updateUploadItem(id, { progress: percent });
        });
        updateUploadItem(id, {
          progress: 100,
          state: "accepted",
          message:
            res.document.status === "indexed"
              ? `Indexed (${res.document.chunk_count} chunks)`
              : "Uploaded — queued for processing",
        });
        void queryClient.invalidateQueries({ queryKey: ["documents", kbId] });
        void queryClient.invalidateQueries({ queryKey: ["knowledge-base", kbId] });
        void queryClient.invalidateQueries({ queryKey: ["knowledge-bases"] });
      } catch (err) {
        updateUploadItem(id, {
          state: "error",
          message: err instanceof ApiError ? err.message : "Upload failed.",
        });
      }
    }
  };

  const docs = docsQuery.data?.items ?? [];

  if (kbQuery.isError) {
    return (
      <div className="surface-card rounded-2xl p-8 text-center">
        <h2 className="text-lg font-semibold" style={{ color: "var(--status-err)" }}>
          Knowledge base unavailable
        </h2>
        <p className="mt-2 text-sm" style={{ color: "var(--text-secondary)" }}>
          {kbQuery.error instanceof Error
            ? kbQuery.error.message
            : "This knowledge base could not be found."}
        </p>
        <Link
          to="/knowledge-base"
          className="mt-5 inline-flex items-center gap-2 rounded-lg border px-4 py-2 text-sm font-medium"
          style={{ borderColor: "var(--border-subtle)", color: "var(--text-primary)" }}
        >
          <ArrowLeft className="h-4 w-4" />
          Back to knowledge bases
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="space-y-3">
        <Link
          to="/knowledge-base"
          className="inline-flex items-center gap-1.5 text-xs font-medium hover:underline underline-offset-4"
          style={{ color: "var(--text-muted)" }}
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          All knowledge bases
        </Link>

        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
          <div className="min-w-0">
            <h2
              className="truncate text-2xl font-semibold tracking-tight"
              style={{ color: "var(--text-primary)" }}
            >
              {kbQuery.data?.name ?? "Loading..."}
            </h2>
            <p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>
              {kbQuery.data?.description ||
                `${kbQuery.data?.document_count ?? 0} documents in this knowledge base.`}
            </p>
          </div>
          <button
            type="button"
            onClick={() => {
              void kbQuery.refetch();
              void docsQuery.refetch();
            }}
            className="inline-flex items-center gap-2 self-start rounded-lg border px-3 py-2 text-xs font-medium"
            style={{
              backgroundColor: "var(--bg-surface)",
              borderColor: "var(--border-subtle)",
              color: "var(--text-secondary)",
            }}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${docsQuery.isFetching ? "animate-spin" : ""}`} />
            Refresh status
          </button>
        </div>
      </div>

      {/* Upload Dropzone */}
      <section aria-label="Upload documents" className="surface-card rounded-2xl p-5">
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragActive(false);
            if (e.dataTransfer.files?.length) {
              void handleFilesSelected(e.dataTransfer.files);
            }
          }}
          className="flex flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-8 text-center transition-colors"
          style={{
            borderColor: dragActive ? "var(--accent)" : "var(--border-strong)",
            backgroundColor: dragActive ? "var(--accent-soft)" : "var(--bg-elevated)",
          }}
        >
          <div
            className="flex h-11 w-11 items-center justify-center rounded-xl"
            style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent-text)" }}
          >
            <UploadCloud className="h-5 w-5" aria-hidden="true" />
          </div>
          <p className="mt-3 text-sm font-medium" style={{ color: "var(--text-primary)" }}>
            Drag and drop files here, or browse from your computer
          </p>
          <p className="mt-1 text-xs" style={{ color: "var(--text-muted)" }}>
            Supported: PDF, DOCX, TXT, Markdown (.md) · Max {MAX_UPLOAD_MB} MB per file ·
            Scanned image-only PDFs are not supported (no OCR).
          </p>
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept=".pdf,.docx,.txt,.md,.markdown"
            aria-label="Upload document file"
            className="sr-only"
            onChange={(e) => {
              if (e.target.files?.length) {
                void handleFilesSelected(e.target.files);
              }
              e.target.value = "";
            }}
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="mt-4 rounded-lg px-4 py-2 text-sm font-medium text-white"
            style={{ backgroundColor: "var(--accent)" }}
          >
            Choose files
          </button>
        </div>

        {/* Upload progress list */}
        {uploads.length > 0 && (
          <ul className="mt-4 space-y-2" aria-label="Upload progress">
            {uploads.map((item) => (
              <li
                key={item.id}
                className="rounded-xl border px-3.5 py-2.5 text-xs"
                style={{
                  backgroundColor: "var(--bg-elevated)",
                  borderColor:
                    item.state === "error" ? "var(--status-err)" : "var(--border-subtle)",
                }}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate font-medium" style={{ color: "var(--text-primary)" }}>
                    {item.filename} ({formatFileSize(item.sizeBytes)})
                  </span>
                  <div className="flex items-center gap-2 shrink-0">
                    <span
                      style={{
                        color:
                          item.state === "error"
                            ? "var(--status-err)"
                            : item.state === "accepted"
                              ? "var(--status-ok)"
                              : "var(--text-secondary)",
                      }}
                    >
                      {item.state === "uploading"
                        ? `${item.progress}%`
                        : item.message || item.state}
                    </span>
                    <button
                      type="button"
                      onClick={() => setUploads((prev) => prev.filter((u) => u.id !== item.id))}
                      aria-label={`Dismiss upload status for ${item.filename}`}
                      style={{ color: "var(--text-muted)" }}
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
                {item.state === "uploading" && (
                  <div
                    className="mt-2 h-1.5 w-full overflow-hidden rounded-full"
                    style={{ backgroundColor: "var(--bg-hover)" }}
                  >
                    <div
                      className="h-full rounded-full transition-all duration-150"
                      style={{
                        width: `${item.progress}%`,
                        backgroundColor: "var(--accent)",
                      }}
                    />
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Filters */}
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter by status">
          {STATUS_TABS.map((tab) => {
            const active = statusFilter === tab.value;
            return (
              <button
                key={tab.label}
                type="button"
                aria-pressed={active}
                onClick={() => {
                  setStatusFilter(tab.value);
                  setPage(1);
                }}
                className="rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors"
                style={{
                  backgroundColor: active ? "var(--accent-soft)" : "var(--bg-surface)",
                  borderColor: active ? "var(--accent)" : "var(--border-subtle)",
                  color: active ? "var(--accent-text)" : "var(--text-secondary)",
                }}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <div className="relative">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2"
              style={{ color: "var(--text-muted)" }}
              aria-hidden="true"
            />
            <input
              type="search"
              value={searchInput}
              onChange={(e) => {
                setSearchInput(e.target.value);
                setPage(1);
              }}
              placeholder="Search documents..."
              aria-label="Search documents"
              className="w-full rounded-lg border py-1.5 pr-3 pl-8 text-xs sm:w-52"
              style={{
                backgroundColor: "var(--bg-surface)",
                borderColor: "var(--border-subtle)",
                color: "var(--text-primary)",
              }}
            />
          </div>

          <select
            aria-label="Filter by file format"
            value={sourceFilter}
            onChange={(e) => {
              setSourceFilter(e.target.value as "" | DocumentSourceType);
              setPage(1);
            }}
            className="rounded-lg border px-3 py-1.5 text-xs"
            style={{
              backgroundColor: "var(--bg-surface)",
              borderColor: "var(--border-subtle)",
              color: "var(--text-primary)",
            }}
          >
            <option value="">All formats</option>
            <option value="pdf">PDF</option>
            <option value="docx">DOCX</option>
            <option value="txt">TXT</option>
            <option value="md">Markdown</option>
          </select>
        </div>
      </div>

      {/* Document List */}
      <section aria-label="Documents" className="surface-card overflow-hidden rounded-2xl">
        {docsQuery.isLoading && (
          <div className="space-y-3 p-5">
            {[0, 1, 2].map((i) => (
              <div
                key={i}
                className="h-14 animate-pulse rounded-lg"
                style={{ backgroundColor: "var(--bg-elevated)" }}
              />
            ))}
          </div>
        )}

        {docsQuery.isError && (
          <div
            role="alert"
            className="flex flex-col items-start justify-between gap-3 p-6 sm:flex-row sm:items-center"
          >
            <div className="flex items-start gap-2.5">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" style={{ color: "var(--status-err)" }} />
              <div>
                <p className="text-sm font-medium" style={{ color: "var(--status-err)" }}>
                  Failed to load documents
                </p>
                <p className="text-xs" style={{ color: "var(--text-secondary)" }}>
                  {docsQuery.error instanceof Error
                    ? docsQuery.error.message
                    : "Unable to fetch documents."}
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => void docsQuery.refetch()}
              className="rounded-lg border px-3 py-1.5 text-xs font-medium"
              style={{ borderColor: "var(--border-subtle)", color: "var(--text-primary)" }}
            >
              Retry
            </button>
          </div>
        )}

        {docsQuery.data && docs.length === 0 && (
          <div className="px-6 py-12 text-center">
            <FileText
              className="mx-auto h-8 w-8"
              style={{ color: "var(--text-muted)" }}
              aria-hidden="true"
            />
            <h3 className="mt-3 text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
              No documents found
            </h3>
            <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
              {statusFilter || sourceFilter || searchInput.trim()
                ? "Try clearing your active search or filters."
                : "Upload a PDF, DOCX, TXT, or Markdown file above to start ingestion."}
            </p>
          </div>
        )}

        {docs.length > 0 && (
          <ul className="divide-y" style={{ borderColor: "var(--border-subtle)" }}>
            {docs.map((doc) => (
              <li
                key={doc.id}
                className="flex flex-col gap-3 px-5 py-4 transition-colors sm:flex-row sm:items-center sm:justify-between"
                style={{ borderColor: "var(--border-subtle)" }}
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className="truncate text-sm font-medium"
                      style={{ color: "var(--text-primary)" }}
                    >
                      {doc.original_filename || doc.title}
                    </span>
                    <span
                      className="rounded px-1.5 py-0.5 font-mono text-[10px] uppercase"
                      style={{
                        backgroundColor: "var(--bg-elevated)",
                        color: "var(--text-muted)",
                        border: "1px solid var(--border-subtle)",
                      }}
                    >
                      {doc.source_type}
                    </span>
                    <DocumentStatusBadge status={doc.status} />
                  </div>
                  <div
                    className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs"
                    style={{ color: "var(--text-muted)" }}
                  >
                    <span>{formatFileSize(doc.file_size_bytes)}</span>
                    {doc.page_count !== null && <span>{doc.page_count} pages</span>}
                    <span>{doc.chunk_count} chunks</span>
                    <span>Uploaded {formatShortDate(doc.created_at)}</span>
                  </div>
                  {doc.status === "failed" && doc.error_message && (
                    <p
                      className="text-xs"
                      style={{ color: "var(--status-err)" }}
                    >
                      {doc.error_message}
                    </p>
                  )}
                </div>

                <div className="flex shrink-0 items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => setPreviewDoc(doc)}
                    className="inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium"
                    style={{
                      borderColor: "var(--border-subtle)",
                      backgroundColor: "var(--bg-elevated)",
                      color: "var(--text-secondary)",
                    }}
                  >
                    <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                    Chunks
                  </button>
                  {doc.status === "failed" && (
                    <button
                      type="button"
                      disabled={retryMutation.isPending}
                      onClick={() => retryMutation.mutate(doc)}
                      aria-label={`Retry processing ${doc.original_filename || doc.title}`}
                      className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-medium disabled:opacity-50"
                      style={{
                        borderColor: "var(--status-warn)",
                        backgroundColor: "var(--status-warn-soft)",
                        color: "var(--status-warn)",
                      }}
                    >
                      <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                      Retry
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => setDeleteTarget(doc)}
                    aria-label={`Delete ${doc.original_filename || doc.title}`}
                    className="rounded-lg border p-1.5"
                    style={{
                      borderColor: "var(--border-subtle)",
                      color: "var(--status-err)",
                    }}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}

        {docsQuery.data && docsQuery.data.total > pageSize && (
          <div
            className="flex items-center justify-between border-t px-5 py-3 text-xs"
            style={{ borderColor: "var(--border-subtle)", color: "var(--text-secondary)" }}
          >
            <span>
              Page {page} · {docsQuery.data.total} total documents
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={page === 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 disabled:opacity-40"
                style={{ borderColor: "var(--border-subtle)" }}
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                Prev
              </button>
              <button
                type="button"
                disabled={!docsQuery.data.has_more}
                onClick={() => setPage((p) => p + 1)}
                className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 disabled:opacity-40"
                style={{ borderColor: "var(--border-subtle)" }}
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}
      </section>

      <ChunkPreviewDrawer document={previewDoc} onClose={() => setPreviewDoc(null)} />

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title={`Delete "${deleteTarget?.original_filename || deleteTarget?.title || ""}"?`}
        description="This permanently removes the document record, its extracted chunks, embeddings, and the stored file from disk."
        confirmLabel="Delete document"
        destructive
        busy={deleteMutation.isPending}
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => {
          if (deleteTarget) deleteMutation.mutate(deleteTarget);
        }}
      />
    </div>
  );
}
