import { Send, Square } from "lucide-react";
import { useState } from "react";

const MAX_QUESTION_CHARS = 4000;

interface MessageComposerProps {
  disabled: boolean;
  isStreaming: boolean;
  onSend: (question: string) => void;
  onStop: () => void;
}

export function MessageComposer({
  disabled,
  isStreaming,
  onSend,
  onStop,
}: MessageComposerProps) {
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);

  const submit = () => {
    const trimmed = value.trim();
    if (!trimmed) {
      setError("Enter a question before sending.");
      return;
    }
    if (trimmed.length > MAX_QUESTION_CHARS) {
      setError(`Questions cannot exceed ${MAX_QUESTION_CHARS} characters.`);
      return;
    }
    setError(null);
    setValue("");
    onSend(trimmed);
  };

  return (
    <div
      className="border-t p-3 md:p-4"
      style={{
        backgroundColor: "var(--bg-surface)",
        borderColor: "var(--border-subtle)",
      }}
    >
      {error && (
        <p role="alert" className="mb-2 text-xs" style={{ color: "var(--status-err)" }}>
          {error}
        </p>
      )}
      <div className="flex items-end gap-2">
        <label htmlFor="chat-composer" className="sr-only">
          Ask a question
        </label>
        <textarea
          id="chat-composer"
          rows={2}
          maxLength={MAX_QUESTION_CHARS}
          value={value}
          disabled={disabled || isStreaming}
          onChange={(e) => {
            setValue(e.target.value);
            if (error) setError(null);
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              if (!disabled && !isStreaming) submit();
            }
          }}
          placeholder={
            disabled
              ? "Select a knowledge base to start asking questions..."
              : "Ask a question about your documents... (Enter to send, Shift+Enter for new line)"
          }
          className="min-h-[44px] flex-1 resize-none rounded-xl border px-3.5 py-2.5 text-sm disabled:opacity-60"
          style={{
            backgroundColor: "var(--bg-elevated)",
            borderColor: "var(--border-strong)",
            color: "var(--text-primary)",
          }}
        />
        {isStreaming ? (
          <button
            type="button"
            onClick={onStop}
            aria-label="Stop generating"
            className="inline-flex h-11 shrink-0 items-center justify-center gap-1.5 rounded-xl px-4 text-sm font-medium text-white"
            style={{ backgroundColor: "var(--status-err)" }}
          >
            <Square className="h-3.5 w-3.5 fill-current" aria-hidden="true" />
            Stop
          </button>
        ) : (
          <button
            type="button"
            onClick={submit}
            disabled={disabled}
            aria-label="Send message"
            className="inline-flex h-11 shrink-0 items-center justify-center gap-1.5 rounded-xl px-4 text-sm font-medium text-white disabled:opacity-50"
            style={{ backgroundColor: "var(--accent)" }}
          >
            <Send className="h-4 w-4" aria-hidden="true" />
            Send
          </button>
        )}
      </div>
      <div className="mt-1.5 flex items-center justify-between text-[11px]" style={{ color: "var(--text-muted)" }}>
        <span>Answers are grounded in retrieved sources only.</span>
        <span className="font-mono">
          {value.length}/{MAX_QUESTION_CHARS}
        </span>
      </div>
    </div>
  );
}
