import { Check, MessageSquare, Pencil, Plus, Trash2, X } from "lucide-react";
import { useState } from "react";
import type { Conversation } from "../../types/api";
import { formatShortDate } from "../../utils/format";

interface ConversationSidebarProps {
  conversations: Conversation[];
  activeId: string | null;
  loading: boolean;
  creating: boolean;
  canCreate: boolean;
  onSelect: (conversation: Conversation) => void;
  onCreate: () => void;
  onRename: (conversationId: string, title: string) => void;
  onDelete: (conversation: Conversation) => void;
}

export function ConversationSidebar({
  conversations,
  activeId,
  loading,
  creating,
  canCreate,
  onSelect,
  onCreate,
  onRename,
  onDelete,
}: ConversationSidebarProps) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draftTitle, setDraftTitle] = useState("");

  const startRename = (conv: Conversation) => {
    setEditingId(conv.id);
    setDraftTitle(conv.title);
  };

  const commitRename = (convId: string) => {
    const trimmed = draftTitle.trim();
    if (trimmed) {
      onRename(convId, trimmed);
    }
    setEditingId(null);
  };

  return (
    <div className="flex h-full flex-col">
      <div className="border-b p-3" style={{ borderColor: "var(--border-subtle)" }}>
        <button
          type="button"
          disabled={!canCreate || creating}
          onClick={onCreate}
          className="flex w-full items-center justify-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
          style={{ backgroundColor: "var(--accent)" }}
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          {creating ? "Creating..." : "New chat"}
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-2">
        {loading && (
          <div className="space-y-2 p-1">
            {[0, 1, 2].map((idx) => (
              <div
                key={idx}
                className="h-12 animate-pulse rounded-lg"
                style={{ backgroundColor: "var(--bg-elevated)" }}
              />
            ))}
          </div>
        )}

        {!loading && conversations.length === 0 && (
          <div className="px-3 py-8 text-center text-xs" style={{ color: "var(--text-muted)" }}>
            <MessageSquare className="mx-auto mb-2 h-5 w-5 opacity-60" aria-hidden="true" />
            No conversations yet. Start a new chat to ask grounded questions.
          </div>
        )}

        <ul className="space-y-1" aria-label="Conversation history">
          {conversations.map((conv) => {
            const active = conv.id === activeId;
            const isEditing = editingId === conv.id;

            return (
              <li
                key={conv.id}
                className="group rounded-lg transition-colors"
                style={{
                  backgroundColor: active ? "var(--accent-soft)" : "transparent",
                }}
              >
                {isEditing ? (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      commitRename(conv.id);
                    }}
                    className="flex items-center gap-1 p-1.5"
                  >
                    <input
                      type="text"
                      aria-label="Rename conversation title"
                      value={draftTitle}
                      onChange={(e) => setDraftTitle(e.target.value)}
                      maxLength={255}
                      autoFocus
                      className="min-w-0 flex-1 rounded border px-2 py-1 text-xs"
                      style={{
                        backgroundColor: "var(--bg-surface)",
                        borderColor: "var(--border-strong)",
                        color: "var(--text-primary)",
                      }}
                    />
                    <button
                      type="submit"
                      aria-label="Save conversation name"
                      className="rounded p-1"
                      style={{ color: "var(--status-ok)" }}
                    >
                      <Check className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => setEditingId(null)}
                      aria-label="Cancel rename"
                      className="rounded p-1"
                      style={{ color: "var(--text-muted)" }}
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </form>
                ) : (
                  <div className="flex items-center justify-between gap-1 px-2.5 py-2">
                    <button
                      type="button"
                      onClick={() => onSelect(conv)}
                      className="min-w-0 flex-1 text-left"
                    >
                      <div
                        className="truncate text-xs font-medium"
                        style={{ color: active ? "var(--accent-text)" : "var(--text-primary)" }}
                      >
                        {conv.title}
                      </div>
                      <div className="mt-0.5 text-[10px]" style={{ color: "var(--text-muted)" }}>
                        {conv.message_count} msgs · {formatShortDate(conv.updated_at)}
                      </div>
                    </button>
                    <div className="flex shrink-0 items-center gap-0.5 opacity-80 sm:opacity-0 sm:group-hover:opacity-100">
                      <button
                        type="button"
                        onClick={() => startRename(conv)}
                        aria-label={`Rename ${conv.title}`}
                        className="rounded p-1"
                        style={{ color: "var(--text-muted)" }}
                      >
                        <Pencil className="h-3 w-3" />
                      </button>
                      <button
                        type="button"
                        onClick={() => onDelete(conv)}
                        aria-label={`Delete ${conv.title}`}
                        className="rounded p-1"
                        style={{ color: "var(--status-err)" }}
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
