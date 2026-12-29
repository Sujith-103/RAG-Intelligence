import { AlertTriangle, Bot, Check, Copy, RotateCcw, Sparkles, User } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ChatMessage, EvidenceIndicators, MessageCitation } from "../../types/api";
import { CitationList } from "./CitationList";

interface MessageListProps {
  messages: ChatMessage[];
  indicatorsByMsgId?: Record<string, EvidenceIndicators>;
  pendingUserQuestion: string | null;
  streamingText: string;
  streamingCitations: MessageCitation[];
  isStreaming: boolean;
  failedQuestion: string | null;
  errorMessage: string | null;
  onRetryFailed: (question: string) => void;
}

export function MessageList({
  messages,
  indicatorsByMsgId = {},
  pendingUserQuestion,
  streamingText,
  streamingCitations,
  isStreaming,
  failedQuestion,
  errorMessage,
  onRetryFailed,
}: MessageListProps) {
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView?.({ behavior: "smooth" });
  }, [messages.length, streamingText, pendingUserQuestion]);

  const copyAnswer = async (id: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      window.setTimeout(() => setCopiedId(null), 1500);
    } catch {
      // Ignore clipboard errors.
    }
  };

  if (messages.length === 0 && !pendingUserQuestion && !isStreaming && !errorMessage) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center px-6 py-12 text-center">
        <div
          className="flex h-12 w-12 items-center justify-center rounded-2xl"
          style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent-text)" }}
        >
          <Sparkles className="h-6 w-6" aria-hidden="true" />
        </div>
        <h3 className="mt-4 text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
          Ask your knowledge base
        </h3>
        <p className="mt-1.5 max-w-md text-sm" style={{ color: "var(--text-secondary)" }}>
          Every answer is grounded in retrieved document chunks with verifiable citations, page
          numbers, and section excerpts.
        </p>
      </div>
    );
  }

  return (
    <div className="flex-1 space-y-5 overflow-y-auto p-4 md:p-6">
      {messages.map((msg) => {
        const isUser = msg.role === "user";
        return (
          <div key={msg.id} className={`flex gap-3 ${isUser ? "justify-end" : "justify-start"}`}>
            {!isUser && (
              <div
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg"
                style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent-text)" }}
              >
                <Bot className="h-4 w-4" aria-hidden="true" />
              </div>
            )}

            <div
              className={`max-w-3xl rounded-2xl border px-4 py-3 text-sm ${
                isUser ? "rounded-br-md" : "w-full rounded-bl-md"
              }`}
              style={{
                backgroundColor: isUser ? "var(--accent-soft)" : "var(--bg-surface)",
                borderColor: isUser ? "var(--accent)" : "var(--border-subtle)",
                color: "var(--text-primary)",
              }}
            >
              {msg.insufficient_evidence && !isUser && (
                <div
                  className="mb-2 inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[11px] font-medium"
                  style={{ backgroundColor: "var(--status-warn-soft)", color: "var(--status-warn)" }}
                >
                  <AlertTriangle className="h-3 w-3" aria-hidden="true" />
                  Insufficient evidence in selected documents
                </div>
              )}

              {!isUser && indicatorsByMsgId[msg.id]?.potential_conflict_detected && (
                <div
                  role="note"
                  className="mb-2 inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[11px] font-medium"
                  style={{ backgroundColor: "var(--status-warn-soft)", color: "var(--status-warn)" }}
                >
                  <AlertTriangle className="h-3 w-3" aria-hidden="true" />
                  Potential conflict detected across sources
                </div>
              )}

              <p className="whitespace-pre-wrap leading-relaxed">{msg.content}</p>

              {!isUser && <CitationList citations={msg.citations} />}

              {!isUser && indicatorsByMsgId[msg.id] && !msg.insufficient_evidence && (
                <div
                  className="mt-2 flex flex-wrap items-center gap-2 text-[11px]"
                  style={{ color: "var(--text-muted)" }}
                >
                  <span>
                    {indicatorsByMsgId[msg.id].supporting_source_count}{" "}
                    {indicatorsByMsgId[msg.id].supporting_source_count === 1 ? "source" : "sources"}{" "}
                    cited across {indicatorsByMsgId[msg.id].distinct_document_count}{" "}
                    {indicatorsByMsgId[msg.id].distinct_document_count === 1 ? "doc" : "docs"}
                  </span>
                  {indicatorsByMsgId[msg.id].citation_coverage_ratio !== null && (
                    <span className="font-mono">
                      · coverage {indicatorsByMsgId[msg.id].citation_coverage_ratio!.toFixed(2)}
                    </span>
                  )}
                </div>
              )}

              {!isUser && (
                <div
                  className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-[11px]"
                  style={{ color: "var(--text-muted)" }}
                >
                  <span className="font-mono">
                    {msg.retrieval_strategy ?? "rag"}
                    {msg.retrieval_latency_ms !== null
                      ? ` · ret ${msg.retrieval_latency_ms.toFixed(0)}ms`
                      : ""}
                    {msg.generation_latency_ms !== null && msg.generation_latency_ms > 0
                      ? ` · gen ${msg.generation_latency_ms.toFixed(0)}ms`
                      : ""}
                  </span>
                  <button
                    type="button"
                    onClick={() => void copyAnswer(msg.id, msg.content)}
                    aria-label="Copy answer"
                    className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 transition-colors hover:opacity-90"
                    style={{ color: "var(--text-muted)" }}
                  >
                    {copiedId === msg.id ? (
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
              )}
            </div>

            {isUser && (
              <div
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border"
                style={{
                  backgroundColor: "var(--bg-elevated)",
                  borderColor: "var(--border-subtle)",
                  color: "var(--text-secondary)",
                }}
              >
                <User className="h-4 w-4" aria-hidden="true" />
              </div>
            )}
          </div>
        );
      })}

      {pendingUserQuestion && (
        <div className="flex justify-end gap-3">
          <div
            className="max-w-3xl rounded-2xl rounded-br-md border px-4 py-3 text-sm"
            style={{
              backgroundColor: "var(--accent-soft)",
              borderColor: "var(--accent)",
              color: "var(--text-primary)",
            }}
          >
            <p className="whitespace-pre-wrap leading-relaxed">{pendingUserQuestion}</p>
          </div>
        </div>
      )}

      {isStreaming && (
        <div className="flex justify-start gap-3">
          <div
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg"
            style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent-text)" }}
          >
            <Bot className="h-4 w-4" aria-hidden="true" />
          </div>
          <div
            className="w-full max-w-3xl rounded-2xl rounded-bl-md border px-4 py-3 text-sm"
            style={{
              backgroundColor: "var(--bg-surface)",
              borderColor: "var(--border-subtle)",
              color: "var(--text-primary)",
            }}
          >
            <p className="whitespace-pre-wrap leading-relaxed">
              {streamingText || "Searching knowledge base..."}
              <span
                aria-hidden="true"
                className="ml-0.5 inline-block h-4 w-1.5 animate-pulse align-middle"
                style={{ backgroundColor: "var(--accent)" }}
              />
            </p>
            {streamingCitations.length > 0 && <CitationList citations={streamingCitations} />}
          </div>
        </div>
      )}

      {errorMessage && (
        <div
          role="alert"
          className="flex flex-col items-start justify-between gap-3 rounded-xl border px-4 py-3 text-sm sm:flex-row sm:items-center"
          style={{
            backgroundColor: "var(--status-err-soft)",
            borderColor: "var(--status-err)",
            color: "var(--status-err)",
          }}
        >
          <span>{errorMessage}</span>
          {failedQuestion && (
            <button
              type="button"
              onClick={() => onRetryFailed(failedQuestion)}
              className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium"
              style={{
                borderColor: "var(--status-err)",
                backgroundColor: "var(--bg-surface)",
                color: "var(--status-err)",
              }}
            >
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              Retry
            </button>
          )}
        </div>
      )}

      <div ref={bottomRef} />
    </div>
  );
}
