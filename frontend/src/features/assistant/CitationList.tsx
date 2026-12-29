import { Check, ChevronDown, ChevronUp, Copy, FileText } from "lucide-react";
import { useState } from "react";
import type { MessageCitation } from "../../types/api";

interface CitationListProps {
  citations: MessageCitation[];
}

export function CitationList({ citations }: CitationListProps) {
  const [expandedId, setExpandedId] = useState<number | null>(null);
  const [copiedId, setCopiedId] = useState<number | null>(null);

  if (citations.length === 0) return null;

  const handleCopyCitation = async (cite: MessageCitation) => {
    const location = [
      cite.page_number !== null ? `Page ${cite.page_number}` : null,
      cite.section_heading,
    ]
      .filter(Boolean)
      .join(", ");
    const text = `[${cite.citation_index}] ${cite.document_title}${location ? ` (${location})` : ""}: "${cite.excerpt}"`;
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(cite.citation_index);
      window.setTimeout(() => setCopiedId(null), 1500);
    } catch {
      // Clipboard may be unavailable in restricted contexts.
    }
  };

  return (
    <div className="mt-3 space-y-2 border-t pt-3" style={{ borderColor: "var(--border-subtle)" }}>
      <div className="text-[11px] font-medium uppercase tracking-wide" style={{ color: "var(--text-muted)" }}>
        Sources ({citations.length})
      </div>
      <div className="flex flex-wrap gap-1.5">
        {citations.map((cite) => {
          const isOpen = expandedId === cite.citation_index;
          return (
            <button
              key={`${cite.citation_index}-${cite.chunk_id ?? cite.document_title}`}
              type="button"
              aria-expanded={isOpen}
              onClick={() => setExpandedId(isOpen ? null : cite.citation_index)}
              className="inline-flex max-w-full items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs transition-colors"
              style={{
                backgroundColor: isOpen ? "var(--accent-soft)" : "var(--bg-elevated)",
                borderColor: isOpen ? "var(--accent)" : "var(--border-subtle)",
                color: isOpen ? "var(--accent-text)" : "var(--text-secondary)",
              }}
            >
              <span className="font-mono font-semibold">[{cite.citation_index}]</span>
              <FileText className="h-3 w-3 shrink-0" aria-hidden="true" />
              <span className="truncate max-w-[180px]">{cite.document_title}</span>
              {cite.page_number !== null && (
                <span className="shrink-0 opacity-75">p.{cite.page_number}</span>
              )}
              {isOpen ? (
                <ChevronUp className="h-3 w-3 shrink-0" aria-hidden="true" />
              ) : (
                <ChevronDown className="h-3 w-3 shrink-0" aria-hidden="true" />
              )}
            </button>
          );
        })}
      </div>

      {expandedId !== null && (() => {
        const cite = citations.find((c) => c.citation_index === expandedId);
        if (!cite) return null;
        return (
          <div
            className="rounded-xl border p-3 text-xs"
            style={{
              backgroundColor: "var(--bg-elevated)",
              borderColor: "var(--border-subtle)",
            }}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2 font-medium" style={{ color: "var(--text-primary)" }}>
                <span className="font-mono" style={{ color: "var(--accent-text)" }}>
                  [{cite.citation_index}]
                </span>
                <span>{cite.document_title}</span>
                {cite.page_number !== null && (
                  <span style={{ color: "var(--text-muted)" }}>Page {cite.page_number}</span>
                )}
                {cite.section_heading && (
                  <span style={{ color: "var(--text-secondary)" }}>· {cite.section_heading}</span>
                )}
              </div>
              <button
                type="button"
                onClick={() => void handleCopyCitation(cite)}
                aria-label={`Copy citation ${cite.citation_index}`}
                className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 transition-colors"
                style={{ color: "var(--text-muted)" }}
              >
                {copiedId === cite.citation_index ? (
                  <>
                    <Check className="h-3 w-3" style={{ color: "var(--status-ok)" }} />
                    Copied
                  </>
                ) : (
                  <>
                    <Copy className="h-3 w-3" />
                    Copy
                  </>
                )}
              </button>
            </div>
            <p className="mt-2 leading-relaxed" style={{ color: "var(--text-secondary)" }}>
              &ldquo;{cite.excerpt}&rdquo;
            </p>
          </div>
        );
      })()}
    </div>
  );
}
