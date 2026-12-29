import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, FileText, Hash, X } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import type { DocumentItem } from "../types/api";
import { DocumentStatusBadge } from "./DocumentStatusBadge";

interface ChunkPreviewDrawerProps {
  document: DocumentItem | null;
  onClose: () => void;
}

export function ChunkPreviewDrawer({ document, onClose }: ChunkPreviewDrawerProps) {
  const accessToken = useAuthStore((s) => s.accessToken);
  const [page, setPage] = useState(1);

  useEffect(() => {
    setPage(1);
  }, [document?.id]);

  useEffect(() => {
    if (!document) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [document, onClose]);

  const chunksQuery = useQuery({
    queryKey: ["document-chunks", document?.id, page],
    queryFn: () => api.listDocumentChunks(accessToken!, document!.id, page, 10),
    enabled: Boolean(document && accessToken),
  });

  if (!document) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <button
        type="button"
        aria-label="Close chunk preview overlay"
        className="fixed inset-0 bg-black/60"
        onClick={onClose}
      />
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={`Chunks for ${document.title}`}
        className="relative z-10 flex h-full w-full max-w-2xl flex-col border-l shadow-2xl"
        style={{
          backgroundColor: "var(--bg-surface)",
          borderColor: "var(--border-subtle)",
        }}
      >
        <div
          className="flex items-start justify-between gap-4 border-b p-5"
          style={{ borderColor: "var(--border-subtle)" }}
        >
          <div className="min-w-0 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <FileText className="h-4 w-4 shrink-0" style={{ color: "var(--accent-text)" }} />
              <h2
                className="truncate text-base font-semibold"
                style={{ color: "var(--text-primary)" }}
              >
                {document.original_filename || document.title}
              </h2>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-xs" style={{ color: "var(--text-muted)" }}>
              <DocumentStatusBadge status={document.status} />
              <span className="uppercase font-mono">{document.source_type}</span>
              {document.page_count !== null && <span>{document.page_count} pages</span>}
              <span>{document.chunk_count} chunks</span>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close chunk preview"
            className="rounded-lg border p-1.5"
            style={{ borderColor: "var(--border-subtle)", color: "var(--text-secondary)" }}
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 space-y-3 overflow-y-auto p-5">
          {chunksQuery.isLoading && (
            <div className="space-y-3">
              {[0, 1, 2].map((idx) => (
                <div
                  key={idx}
                  className="h-28 animate-pulse rounded-xl"
                  style={{ backgroundColor: "var(--bg-elevated)" }}
                />
              ))}
            </div>
          )}

          {chunksQuery.isError && (
            <div
              role="alert"
              className="rounded-xl border p-4 text-sm"
              style={{
                backgroundColor: "var(--status-err-soft)",
                borderColor: "var(--status-err)",
                color: "var(--status-err)",
              }}
            >
              {chunksQuery.error instanceof Error
                ? chunksQuery.error.message
                : "Failed to load document chunks."}
            </div>
          )}

          {chunksQuery.data && chunksQuery.data.items.length === 0 && (
            <div
              className="rounded-xl border p-8 text-center text-sm"
              style={{
                backgroundColor: "var(--bg-elevated)",
                borderColor: "var(--border-subtle)",
                color: "var(--text-secondary)",
              }}
            >
              {document.status === "failed"
                ? document.error_message || "Document processing failed before chunks were stored."
                : "No chunks are available for this document yet."}
            </div>
          )}

          {chunksQuery.data?.items.map((chunk) => (
            <article
              key={chunk.id}
              className="rounded-xl border p-4"
              style={{
                backgroundColor: "var(--bg-elevated)",
                borderColor: "var(--border-subtle)",
              }}
            >
              <div className="mb-2 flex flex-wrap items-center gap-2 text-xs" style={{ color: "var(--text-muted)" }}>
                <span className="inline-flex items-center gap-1 font-mono font-medium" style={{ color: "var(--accent-text)" }}>
                  <Hash className="h-3 w-3" />
                  Chunk {chunk.chunk_index + 1}
                </span>
                {chunk.page_number !== null && <span>Page {chunk.page_number}</span>}
                {chunk.section_heading && (
                  <span className="truncate font-medium" style={{ color: "var(--text-secondary)" }}>
                    {chunk.section_heading}
                  </span>
                )}
                <span className="ml-auto font-mono">~{chunk.token_count} tok</span>
              </div>
              <p
                className="whitespace-pre-wrap text-sm leading-relaxed"
                style={{ color: "var(--text-primary)" }}
              >
                {chunk.content}
              </p>
            </article>
          ))}
        </div>

        {chunksQuery.data && chunksQuery.data.total > 10 && (
          <div
            className="flex items-center justify-between border-t px-5 py-3 text-xs"
            style={{ borderColor: "var(--border-subtle)", color: "var(--text-secondary)" }}
          >
            <span>
              Page {page} · {chunksQuery.data.total} chunks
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
                disabled={!chunksQuery.data.has_more}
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
      </aside>
    </div>
  );
}
