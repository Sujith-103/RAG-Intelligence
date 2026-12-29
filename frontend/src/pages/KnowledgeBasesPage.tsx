import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  BookOpen,
  FileText,
  FolderPlus,
  Pencil,
  Trash2,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ApiError, api } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import { useToastStore } from "../stores/toastStore";
import type { KnowledgeBase } from "../types/api";
import { formatShortDate } from "../utils/format";

interface KBFormModalProps {
  open: boolean;
  editing: KnowledgeBase | null;
  busy: boolean;
  serverError: string | null;
  onClose: () => void;
  onSubmit: (payload: { name: string; description: string | null }) => void;
}

function KnowledgeBaseFormModal({
  open,
  editing,
  busy,
  serverError,
  onClose,
  onSubmit,
}: KBFormModalProps) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setName(editing?.name ?? "");
      setDescription(editing?.description ?? "");
      setLocalError(null);
    }
  }, [open, editing]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy) onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, busy, onClose]);

  if (!open) return null;

  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = name.trim();
    if (trimmed.length < 2) {
      setLocalError("Knowledge base name must be at least 2 characters.");
      return;
    }
    setLocalError(null);
    onSubmit({ name: trimmed, description: description.trim() || null });
  };

  const errorMessage = localError || serverError;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <button
        type="button"
        aria-label="Close modal overlay"
        className="fixed inset-0 bg-black/60 backdrop-blur-[1px]"
        onClick={() => {
          if (!busy) onClose();
        }}
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="kb-modal-title"
        className="surface-card relative z-10 w-full max-w-md rounded-2xl p-6"
      >
        <div className="flex items-center justify-between">
          <h2
            id="kb-modal-title"
            className="text-lg font-semibold tracking-tight"
            style={{ color: "var(--text-primary)" }}
          >
            {editing ? "Edit knowledge base" : "Create knowledge base"}
          </h2>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            aria-label="Close modal"
            className="rounded-lg p-1"
            style={{ color: "var(--text-muted)" }}
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-5 space-y-4" noValidate>
          {errorMessage && (
            <div
              role="alert"
              className="rounded-lg border px-3.5 py-2.5 text-sm"
              style={{
                backgroundColor: "var(--status-err-soft)",
                borderColor: "var(--status-err)",
                color: "var(--status-err)",
              }}
            >
              {errorMessage}
            </div>
          )}

          <div className="space-y-1.5">
            <label
              htmlFor="kb-name"
              className="block text-xs font-medium"
              style={{ color: "var(--text-secondary)" }}
            >
              Name
            </label>
            <input
              id="kb-name"
              type="text"
              required
              maxLength={150}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g., Engineering Specs"
              className="w-full rounded-lg border px-3.5 py-2.5 text-sm"
              style={{
                backgroundColor: "var(--bg-elevated)",
                borderColor: "var(--border-strong)",
                color: "var(--text-primary)",
              }}
            />
          </div>

          <div className="space-y-1.5">
            <label
              htmlFor="kb-description"
              className="block text-xs font-medium"
              style={{ color: "var(--text-secondary)" }}
            >
              Description (optional)
            </label>
            <textarea
              id="kb-description"
              rows={3}
              maxLength={1000}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="What documents belong in this knowledge base?"
              className="w-full rounded-lg border px-3.5 py-2.5 text-sm"
              style={{
                backgroundColor: "var(--bg-elevated)",
                borderColor: "var(--border-strong)",
                color: "var(--text-primary)",
              }}
            />
          </div>

          <div className="flex items-center justify-end gap-2.5 pt-2">
            <button
              type="button"
              disabled={busy}
              onClick={onClose}
              className="rounded-lg border px-3.5 py-2 text-sm font-medium"
              style={{
                borderColor: "var(--border-subtle)",
                backgroundColor: "var(--bg-elevated)",
                color: "var(--text-secondary)",
              }}
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={busy}
              className="rounded-lg px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
              style={{ backgroundColor: "var(--accent)" }}
            >
              {busy ? "Saving..." : editing ? "Save changes" : "Create"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export function KnowledgeBasesPage() {
  const accessToken = useAuthStore((s) => s.accessToken);
  const pushToast = useToastStore((s) => s.push);
  const queryClient = useQueryClient();

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<KnowledgeBase | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<KnowledgeBase | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const kbQuery = useQuery({
    queryKey: ["knowledge-bases"],
    queryFn: () => api.listKnowledgeBases(accessToken!),
    enabled: Boolean(accessToken),
  });

  const createMutation = useMutation({
    mutationFn: (payload: { name: string; description: string | null }) =>
      api.createKnowledgeBase(accessToken!, payload),
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: ["knowledge-bases"] });
      setModalOpen(false);
      setFormError(null);
      pushToast(`Created "${created.name}".`, "success");
    },
    onError: (err) => {
      setFormError(err instanceof ApiError ? err.message : "Could not create knowledge base.");
    },
  });

  const updateMutation = useMutation({
    mutationFn: ({
      id,
      payload,
    }: {
      id: string;
      payload: { name: string; description: string | null };
    }) => api.updateKnowledgeBase(accessToken!, id, payload),
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: ["knowledge-bases"] });
      void queryClient.invalidateQueries({ queryKey: ["knowledge-base", updated.id] });
      setModalOpen(false);
      setEditing(null);
      setFormError(null);
      pushToast(`Updated "${updated.name}".`, "success");
    },
    onError: (err) => {
      setFormError(err instanceof ApiError ? err.message : "Could not update knowledge base.");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (kb: KnowledgeBase) => api.deleteKnowledgeBase(accessToken!, kb.id),
    onSuccess: (_data, kb) => {
      void queryClient.invalidateQueries({ queryKey: ["knowledge-bases"] });
      setDeleteTarget(null);
      pushToast(`Deleted "${kb.name}".`, "success");
    },
    onError: (err) => {
      setDeleteTarget(null);
      pushToast(
        err instanceof ApiError ? err.message : "Failed to delete knowledge base.",
        "error",
      );
    },
  });

  const openCreate = () => {
    setEditing(null);
    setFormError(null);
    setModalOpen(true);
  };

  const openEdit = (kb: KnowledgeBase) => {
    setEditing(kb);
    setFormError(null);
    setModalOpen(true);
  };

  const items = kbQuery.data?.items ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight" style={{ color: "var(--text-primary)" }}>
            Knowledge Bases
          </h2>
          <p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>
            Organize uploaded PDF, DOCX, TXT, and Markdown documents into isolated collections.
          </p>
        </div>
        <button
          type="button"
          onClick={openCreate}
          className="inline-flex items-center gap-2 self-start rounded-lg px-4 py-2.5 text-sm font-medium text-white transition-opacity hover:opacity-95"
          style={{ backgroundColor: "var(--accent)" }}
        >
          <FolderPlus className="h-4 w-4" aria-hidden="true" />
          New knowledge base
        </button>
      </div>

      {kbQuery.isLoading && (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <div
              key={i}
              className="h-44 animate-pulse rounded-xl border"
              style={{
                backgroundColor: "var(--bg-surface)",
                borderColor: "var(--border-subtle)",
              }}
            />
          ))}
        </div>
      )}

      {kbQuery.isError && (
        <div
          role="alert"
          className="surface-card flex flex-col items-start justify-between gap-4 rounded-xl border p-5 sm:flex-row sm:items-center"
          style={{ borderColor: "var(--status-err)" }}
        >
          <div>
            <h3 className="text-sm font-semibold" style={{ color: "var(--status-err)" }}>
              Failed to load knowledge bases
            </h3>
            <p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>
              {kbQuery.error instanceof Error
                ? kbQuery.error.message
                : "Please verify the backend API and database are running."}
            </p>
          </div>
          <button
            type="button"
            onClick={() => void kbQuery.refetch()}
            className="rounded-lg border px-3.5 py-2 text-xs font-medium"
            style={{ borderColor: "var(--border-subtle)", color: "var(--text-primary)" }}
          >
            Try again
          </button>
        </div>
      )}

      {kbQuery.data && items.length === 0 && (
        <div className="surface-card flex flex-col items-center rounded-2xl px-6 py-14 text-center">
          <div
            className="flex h-12 w-12 items-center justify-center rounded-xl"
            style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent-text)" }}
          >
            <BookOpen className="h-6 w-6" aria-hidden="true" />
          </div>
          <h3 className="mt-4 text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
            No knowledge bases yet
          </h3>
          <p className="mt-1.5 max-w-md text-sm" style={{ color: "var(--text-secondary)" }}>
            Create your first knowledge base to upload PDF, DOCX, TXT, or Markdown files for
            deterministic chunking and embedding preparation.
          </p>
          <button
            type="button"
            onClick={openCreate}
            className="mt-6 inline-flex items-center gap-2 rounded-lg px-4 py-2.5 text-sm font-medium text-white"
            style={{ backgroundColor: "var(--accent)" }}
          >
            <FolderPlus className="h-4 w-4" aria-hidden="true" />
            Create knowledge base
          </button>
        </div>
      )}

      {items.length > 0 && (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {items.map((kb) => (
            <article
              key={kb.id}
              className="surface-card flex flex-col justify-between rounded-xl p-5 transition-colors hover:border-indigo-500/40"
            >
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div
                    className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg"
                    style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent-text)" }}
                  >
                    <BookOpen className="h-4 w-4" aria-hidden="true" />
                  </div>
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => openEdit(kb)}
                      aria-label={`Edit ${kb.name}`}
                      className="rounded-lg p-1.5 transition-colors hover:opacity-80"
                      style={{ color: "var(--text-muted)" }}
                    >
                      <Pencil className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => setDeleteTarget(kb)}
                      aria-label={`Delete ${kb.name}`}
                      className="rounded-lg p-1.5 transition-colors hover:opacity-80"
                      style={{ color: "var(--status-err)" }}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>

                <h3 className="mt-4 text-base font-semibold tracking-tight" style={{ color: "var(--text-primary)" }}>
                  <Link
                    to={`/knowledge-base/${kb.id}`}
                    className="hover:underline underline-offset-4"
                  >
                    {kb.name}
                  </Link>
                </h3>
                <p
                  className="mt-1.5 line-clamp-2 text-sm leading-relaxed"
                  style={{ color: "var(--text-secondary)" }}
                >
                  {kb.description || "No description provided."}
                </p>
              </div>

              <div
                className="mt-5 flex items-center justify-between border-t pt-3.5 text-xs"
                style={{ borderColor: "var(--border-subtle)" }}
              >
                <div className="flex items-center gap-3" style={{ color: "var(--text-muted)" }}>
                  <span className="inline-flex items-center gap-1 font-medium" style={{ color: "var(--text-secondary)" }}>
                    <FileText className="h-3.5 w-3.5" aria-hidden="true" />
                    {kb.document_count} {kb.document_count === 1 ? "doc" : "docs"}
                  </span>
                  <span>{formatShortDate(kb.updated_at)}</span>
                </div>
                <Link
                  to={`/knowledge-base/${kb.id}`}
                  className="inline-flex items-center gap-1 font-medium"
                  style={{ color: "var(--accent-text)" }}
                >
                  Open
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            </article>
          ))}
        </div>
      )}

      <KnowledgeBaseFormModal
        open={modalOpen}
        editing={editing}
        busy={createMutation.isPending || updateMutation.isPending}
        serverError={formError}
        onClose={() => {
          setModalOpen(false);
          setEditing(null);
          setFormError(null);
        }}
        onSubmit={(payload) => {
          if (editing) {
            updateMutation.mutate({ id: editing.id, payload });
          } else {
            createMutation.mutate(payload);
          }
        }}
      />

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title={`Delete "${deleteTarget?.name ?? ""}"?`}
        description="This permanently deletes the knowledge base, all contained documents, extracted chunks, embeddings, and stored files. This action cannot be undone."
        confirmLabel="Delete knowledge base"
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
