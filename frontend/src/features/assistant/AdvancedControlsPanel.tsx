import { Brain, ChevronDown, ChevronUp, Filter, RotateCcw, SlidersHorizontal, Trash2 } from "lucide-react";
import { useState } from "react";
import type { AnswerMode, DocumentItem, MemoryStatusResponse, RetrievalStrategy } from "../../types/api";

const ANSWER_MODES: Array<{ value: AnswerMode; label: string; hint: string }> = [
  { value: "concise", label: "Concise", hint: "Short direct cited answer" },
  { value: "detailed", label: "Detailed", hint: "Thorough cited explanation" },
  { value: "explain", label: "Explain", hint: "Step-by-step breakdown" },
  { value: "summarize", label: "Summarize", hint: "Structured cross-doc summary" },
  { value: "compare", label: "Compare", hint: "Agreements, differences & conflicts" },
];

interface AdvancedControlsPanelProps {
  strategy: RetrievalStrategy;
  answerMode: AnswerMode;
  topK: number;
  rerank: boolean;
  mmrDiversity: boolean;
  selectedDocIds: string[];
  documents: DocumentItem[];
  hasActiveConversation: boolean;
  memory: MemoryStatusResponse | null;
  summarizingMemory: boolean;
  clearingMemory: boolean;
  onChangeStrategy: (value: RetrievalStrategy) => void;
  onChangeAnswerMode: (value: AnswerMode) => void;
  onChangeTopK: (value: number) => void;
  onChangeRerank: (value: boolean) => void;
  onChangeMmrDiversity: (value: boolean) => void;
  onToggleDocument: (docId: string) => void;
  onClearDocuments: () => void;
  onResetDefaults: () => void;
  onSummarizeMemory: () => void;
  onClearMemory: () => void;
}

export function AdvancedControlsPanel({
  strategy,
  answerMode,
  topK,
  rerank,
  mmrDiversity,
  selectedDocIds,
  documents,
  hasActiveConversation,
  memory,
  summarizingMemory,
  clearingMemory,
  onChangeStrategy,
  onChangeAnswerMode,
  onChangeTopK,
  onChangeRerank,
  onChangeMmrDiversity,
  onToggleDocument,
  onClearDocuments,
  onResetDefaults,
  onSummarizeMemory,
  onClearMemory,
}: AdvancedControlsPanelProps) {
  const [open, setOpen] = useState(false);

  const indexedDocs = documents.filter((d) => d.status === "indexed");

  return (
    <div
      className="border-b px-4 py-2"
      style={{ borderColor: "var(--border-subtle)", backgroundColor: "var(--bg-elevated)" }}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
          aria-controls="advanced-rag-controls"
          className="inline-flex items-center gap-1.5 text-xs font-medium"
          style={{ color: "var(--text-secondary)" }}
        >
          <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
          RAG controls
          <span
            className="rounded-full px-1.5 py-0.5 font-mono text-[10px] capitalize"
            style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent-text)" }}
          >
            {answerMode}
          </span>
          {rerank && (
            <span
              className="rounded-full px-1.5 py-0.5 font-mono text-[10px]"
              style={{ backgroundColor: "var(--bg-surface)", color: "var(--text-secondary)" }}
            >
              rerank
            </span>
          )}
          {selectedDocIds.length > 0 && (
            <span
              className="rounded-full px-1.5 py-0.5 font-mono text-[10px]"
              style={{ backgroundColor: "var(--bg-surface)", color: "var(--text-secondary)" }}
            >
              {selectedDocIds.length} doc{selectedDocIds.length === 1 ? "" : "s"}
            </span>
          )}
          {open ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
        </button>

        {hasActiveConversation && memory?.summary && (
          <span
            className="inline-flex items-center gap-1 text-[11px]"
            style={{ color: "var(--text-muted)" }}
          >
            <Brain className="h-3 w-3" aria-hidden="true" />
            Memory summary active
          </span>
        )}
      </div>

      {open && (
        <div id="advanced-rag-controls" className="mt-3 space-y-4 pb-2 text-xs">
          {/* Answer mode */}
          <fieldset className="space-y-1.5">
            <legend className="font-medium" style={{ color: "var(--text-secondary)" }}>
              Answer mode
            </legend>
            <div className="flex flex-wrap gap-1.5">
              {ANSWER_MODES.map((m) => {
                const active = answerMode === m.value;
                return (
                  <button
                    key={m.value}
                    type="button"
                    aria-pressed={active}
                    title={m.hint}
                    onClick={() => onChangeAnswerMode(m.value)}
                    className="rounded-lg border px-2.5 py-1.5 font-medium transition-colors"
                    style={{
                      backgroundColor: active ? "var(--accent-soft)" : "var(--bg-surface)",
                      borderColor: active ? "var(--accent)" : "var(--border-subtle)",
                      color: active ? "var(--accent-text)" : "var(--text-secondary)",
                    }}
                  >
                    {m.label}
                  </button>
                );
              })}
            </div>
          </fieldset>

          {/* Strategy, top-k, rerank, MMR */}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <label className="space-y-1">
              <span className="block font-medium" style={{ color: "var(--text-secondary)" }}>
                Strategy
              </span>
              <select
                value={strategy}
                onChange={(e) => onChangeStrategy(e.target.value as RetrievalStrategy)}
                className="w-full rounded-lg border px-2.5 py-1.5 text-xs"
                style={{
                  backgroundColor: "var(--bg-surface)",
                  borderColor: "var(--border-strong)",
                  color: "var(--text-primary)",
                }}
              >
                <option value="hybrid">Hybrid (RRF)</option>
                <option value="dense">Dense Vector</option>
                <option value="keyword">Keyword (FTS)</option>
              </select>
            </label>

            <label className="space-y-1">
              <span className="block font-medium" style={{ color: "var(--text-secondary)" }}>
                Top-K chunks ({topK})
              </span>
              <input
                type="range"
                min={1}
                max={20}
                value={topK}
                onChange={(e) => onChangeTopK(Number(e.target.value))}
                className="mt-1.5 w-full accent-indigo-500"
              />
            </label>

            <label
              className="flex cursor-pointer items-center gap-2 rounded-lg border px-2.5 py-2"
              style={{
                backgroundColor: "var(--bg-surface)",
                borderColor: "var(--border-subtle)",
                color: "var(--text-primary)",
              }}
            >
              <input
                type="checkbox"
                checked={rerank}
                onChange={(e) => onChangeRerank(e.target.checked)}
                className="accent-indigo-500"
              />
              <span>Enable reranking</span>
            </label>

            <label
              className="flex cursor-pointer items-center gap-2 rounded-lg border px-2.5 py-2"
              style={{
                backgroundColor: "var(--bg-surface)",
                borderColor: "var(--border-subtle)",
                color: "var(--text-primary)",
              }}
            >
              <input
                type="checkbox"
                checked={mmrDiversity}
                onChange={(e) => onChangeMmrDiversity(e.target.checked)}
                className="accent-indigo-500"
              />
              <span>MMR diversity</span>
            </label>
          </div>

          {/* Source document filter */}
          {indexedDocs.length > 0 && (
            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <span
                  className="inline-flex items-center gap-1 font-medium"
                  style={{ color: "var(--text-secondary)" }}
                >
                  <Filter className="h-3.5 w-3.5" aria-hidden="true" />
                  Filter sources (optional — all indexed docs if none selected)
                </span>
                {selectedDocIds.length > 0 && (
                  <button
                    type="button"
                    onClick={onClearDocuments}
                    className="underline"
                    style={{ color: "var(--accent-text)" }}
                  >
                    Clear selection
                  </button>
                )}
              </div>
              <div className="flex max-h-24 flex-wrap gap-1.5 overflow-y-auto">
                {indexedDocs.map((doc) => {
                  const checked = selectedDocIds.includes(doc.id);
                  return (
                    <label
                      key={doc.id}
                      className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border px-2 py-1"
                      style={{
                        backgroundColor: checked ? "var(--accent-soft)" : "var(--bg-surface)",
                        borderColor: checked ? "var(--accent)" : "var(--border-subtle)",
                        color: checked ? "var(--accent-text)" : "var(--text-secondary)",
                      }}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => onToggleDocument(doc.id)}
                        className="accent-indigo-500"
                      />
                      <span className="max-w-[180px] truncate">
                        {doc.original_filename ?? doc.title}
                      </span>
                    </label>
                  );
                })}
              </div>
            </div>
          )}

          {/* Conversation memory controls */}
          {hasActiveConversation && (
            <div
              className="space-y-2 rounded-lg border p-3"
              style={{
                backgroundColor: "var(--bg-surface)",
                borderColor: "var(--border-subtle)",
              }}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span
                  className="inline-flex items-center gap-1.5 font-medium"
                  style={{ color: "var(--text-primary)" }}
                >
                  <Brain className="h-3.5 w-3.5" aria-hidden="true" />
                  Conversation memory
                  <span style={{ color: "var(--text-muted)" }}>
                    ({memory?.total_messages ?? 0} messages)
                  </span>
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={summarizingMemory}
                    onClick={onSummarizeMemory}
                    className="rounded-md border px-2 py-1 font-medium disabled:opacity-60"
                    style={{
                      borderColor: "var(--border-strong)",
                      color: "var(--text-primary)",
                    }}
                  >
                    {summarizingMemory ? "Summarizing..." : "Summarize memory"}
                  </button>
                  {memory?.summary && (
                    <button
                      type="button"
                      disabled={clearingMemory}
                      onClick={onClearMemory}
                      className="inline-flex items-center gap-1 rounded-md border px-2 py-1 font-medium disabled:opacity-60"
                      style={{
                        borderColor: "var(--status-err)",
                        color: "var(--status-err)",
                      }}
                    >
                      <Trash2 className="h-3 w-3" aria-hidden="true" />
                      Clear memory
                    </button>
                  )}
                </div>
              </div>
              {memory?.summary ? (
                <p className="whitespace-pre-wrap leading-relaxed" style={{ color: "var(--text-secondary)" }}>
                  {memory.summary}
                </p>
              ) : (
                <p style={{ color: "var(--text-muted)" }}>
                  No persisted summary yet. Longer conversations summarize older turns into
                  bounded context without deleting message history.
                </p>
              )}
            </div>
          )}

          <div className="flex justify-end">
            <button
              type="button"
              onClick={onResetDefaults}
              className="inline-flex items-center gap-1 font-medium underline"
              style={{ color: "var(--text-muted)" }}
            >
              <RotateCcw className="h-3 w-3" aria-hidden="true" />
              Reset to account defaults
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
