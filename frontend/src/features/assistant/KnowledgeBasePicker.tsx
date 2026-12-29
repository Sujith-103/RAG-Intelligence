import { BookOpen } from "lucide-react";
import { Link } from "react-router-dom";
import type { KnowledgeBase, RetrievalStrategy } from "../../types/api";

interface KnowledgeBasePickerProps {
  knowledgeBases: KnowledgeBase[];
  selectedKbId: string;
  strategy: RetrievalStrategy;
  onSelectKb: (kbId: string) => void;
  onSelectStrategy: (strategy: RetrievalStrategy) => void;
  kbMissing?: boolean;
}

export function KnowledgeBasePicker({
  knowledgeBases,
  selectedKbId,
  strategy,
  onSelectKb,
  onSelectStrategy,
  kbMissing = false,
}: KnowledgeBasePickerProps) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="flex items-center gap-1.5">
        <BookOpen className="h-3.5 w-3.5 shrink-0" style={{ color: "var(--text-muted)" }} aria-hidden="true" />
        <label htmlFor="chat-kb-select" className="sr-only">
          Knowledge base
        </label>
        <select
          id="chat-kb-select"
          value={selectedKbId}
          onChange={(e) => onSelectKb(e.target.value)}
          disabled={knowledgeBases.length === 0}
          className="rounded-lg border px-2.5 py-1.5 text-xs"
          style={{
            backgroundColor: "var(--bg-elevated)",
            borderColor: kbMissing ? "var(--status-warn)" : "var(--border-subtle)",
            color: "var(--text-primary)",
          }}
        >
          {knowledgeBases.length === 0 ? (
            <option value="">No knowledge bases</option>
          ) : (
            knowledgeBases.map((kb) => (
              <option key={kb.id} value={kb.id}>
                {kb.name} ({kb.document_count})
              </option>
            ))
          )}
        </select>
      </div>

      <label htmlFor="chat-strategy-select" className="sr-only">
        Retrieval strategy
      </label>
      <select
        id="chat-strategy-select"
        value={strategy}
        onChange={(e) => onSelectStrategy(e.target.value as RetrievalStrategy)}
        className="rounded-lg border px-2.5 py-1.5 text-xs"
        style={{
          backgroundColor: "var(--bg-elevated)",
          borderColor: "var(--border-subtle)",
          color: "var(--text-secondary)",
        }}
      >
        <option value="hybrid">Hybrid (RRF)</option>
        <option value="dense">Dense</option>
        <option value="keyword">Keyword</option>
      </select>

      {knowledgeBases.length === 0 && (
        <Link
          to="/knowledge-base"
          className="text-xs underline underline-offset-4"
          style={{ color: "var(--accent-text)" }}
        >
          Create a knowledge base
        </Link>
      )}
    </div>
  );
}
