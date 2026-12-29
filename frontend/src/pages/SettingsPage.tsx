import { Check } from "lucide-react";
import { useState } from "react";
import { ApiError, api } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import { useThemeStore } from "../stores/themeStore";
import type { AnswerMode, ResponseLength, RetrievalStrategy, ThemeMode } from "../types/api";

export function SettingsPage() {
  const { user, accessToken, setUser } = useAuthStore();
  const { mode, setMode } = useThemeStore();

  const [topK, setTopK] = useState<number>(user?.settings_json.default_top_k ?? 5);
  const [strategy, setStrategy] = useState<RetrievalStrategy>(
    user?.settings_json.default_retrieval_strategy ?? "hybrid",
  );
  const [answerMode, setAnswerMode] = useState<AnswerMode>(
    user?.settings_json.default_answer_mode ?? "detailed",
  );
  const [rerankEnabled, setRerankEnabled] = useState<boolean>(
    user?.settings_json.default_rerank_enabled ?? false,
  );
  const [responseLength, setResponseLength] = useState<ResponseLength>(
    user?.settings_json.default_response_length ?? "balanced",
  );
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleSave = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!accessToken) return;
    setSaving(true);
    setMessage(null);
    setError(null);
    try {
      const updated = await api.updateSettings(accessToken, {
        theme: mode,
        default_top_k: topK,
        default_retrieval_strategy: strategy,
        default_answer_mode: answerMode,
        default_rerank_enabled: rerankEnabled,
        default_response_length: responseLength,
      });
      setUser(updated);
      setMessage("Preferences saved to your account.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save preferences.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="max-w-2xl space-y-6">
      <div className="surface-card rounded-xl p-6">
        <h2 className="text-base font-semibold" style={{ color: "var(--text-primary)" }}>
          Account Profile
        </h2>
        <dl className="mt-4 grid gap-4 sm:grid-cols-2">
          <div>
            <dt className="text-xs" style={{ color: "var(--text-muted)" }}>
              Full name
            </dt>
            <dd className="mt-1 text-sm font-medium" style={{ color: "var(--text-primary)" }}>
              {user?.full_name}
            </dd>
          </div>
          <div>
            <dt className="text-xs" style={{ color: "var(--text-muted)" }}>
              Email
            </dt>
            <dd className="mt-1 text-sm font-medium" style={{ color: "var(--text-primary)" }}>
              {user?.email}
            </dd>
          </div>
        </dl>
      </div>

      <form onSubmit={handleSave} className="surface-card space-y-5 rounded-xl p-6">
        <div>
          <h2 className="text-base font-semibold" style={{ color: "var(--text-primary)" }}>
            Appearance & Retrieval Defaults
          </h2>
          <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
            Theme changes apply immediately; saving persists defaults to the backend API.
          </p>
        </div>

        <fieldset className="space-y-2">
          <legend className="text-xs font-medium" style={{ color: "var(--text-secondary)" }}>
            Theme
          </legend>
          <div className="grid grid-cols-3 gap-2">
            {(["dark", "light", "system"] as ThemeMode[]).map((option) => (
              <button
                key={option}
                type="button"
                onClick={() => setMode(option)}
                aria-pressed={mode === option}
                className="rounded-lg border px-3 py-2 text-sm font-medium capitalize transition-colors"
                style={{
                  backgroundColor: mode === option ? "var(--accent-soft)" : "var(--bg-elevated)",
                  borderColor: mode === option ? "var(--accent)" : "var(--border-subtle)",
                  color: mode === option ? "var(--accent-text)" : "var(--text-secondary)",
                }}
              >
                {option}
              </button>
            ))}
          </div>
        </fieldset>

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <label htmlFor="pref-strategy" className="block text-xs font-medium" style={{ color: "var(--text-secondary)" }}>
              Default retrieval strategy
            </label>
            <select
              id="pref-strategy"
              value={strategy}
              onChange={(e) => setStrategy(e.target.value as RetrievalStrategy)}
              className="w-full rounded-lg border px-3 py-2 text-sm"
              style={{
                backgroundColor: "var(--bg-elevated)",
                borderColor: "var(--border-strong)",
                color: "var(--text-primary)",
              }}
            >
              <option value="hybrid">Hybrid (RRF)</option>
              <option value="dense">Dense Vector</option>
              <option value="keyword">Keyword (FTS)</option>
            </select>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="pref-topk" className="block text-xs font-medium" style={{ color: "var(--text-secondary)" }}>
              Default Top-K ({topK})
            </label>
            <input
              id="pref-topk"
              type="range"
              min={1}
              max={20}
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="mt-2 w-full accent-indigo-500"
            />
          </div>

          <div className="space-y-1.5">
            <label htmlFor="pref-answer-mode" className="block text-xs font-medium" style={{ color: "var(--text-secondary)" }}>
              Default answer mode
            </label>
            <select
              id="pref-answer-mode"
              value={answerMode}
              onChange={(e) => setAnswerMode(e.target.value as AnswerMode)}
              className="w-full rounded-lg border px-3 py-2 text-sm"
              style={{
                backgroundColor: "var(--bg-elevated)",
                borderColor: "var(--border-strong)",
                color: "var(--text-primary)",
              }}
            >
              <option value="concise">Concise</option>
              <option value="detailed">Detailed</option>
              <option value="explain">Explain</option>
              <option value="summarize">Summarize</option>
              <option value="compare">Compare</option>
            </select>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="pref-length" className="block text-xs font-medium" style={{ color: "var(--text-secondary)" }}>
              Preferred response length
            </label>
            <select
              id="pref-length"
              value={responseLength}
              onChange={(e) => setResponseLength(e.target.value as ResponseLength)}
              className="w-full rounded-lg border px-3 py-2 text-sm"
              style={{
                backgroundColor: "var(--bg-elevated)",
                borderColor: "var(--border-strong)",
                color: "var(--text-primary)",
              }}
            >
              <option value="short">Short</option>
              <option value="balanced">Balanced</option>
              <option value="comprehensive">Comprehensive</option>
            </select>
          </div>
        </div>

        <label
          className="flex cursor-pointer items-center gap-2.5 rounded-lg border px-3 py-2.5 text-sm"
          style={{
            backgroundColor: "var(--bg-elevated)",
            borderColor: "var(--border-subtle)",
            color: "var(--text-primary)",
          }}
        >
          <input
            type="checkbox"
            checked={rerankEnabled}
            onChange={(e) => setRerankEnabled(e.target.checked)}
            className="accent-indigo-500"
          />
          <span>Enable reranking by default</span>
        </label>

        {message && (
          <div
            role="status"
            className="flex items-center gap-2 rounded-lg px-3 py-2 text-sm"
            style={{ backgroundColor: "var(--status-ok-soft)", color: "var(--status-ok)" }}
          >
            <Check className="h-4 w-4" aria-hidden="true" />
            {message}
          </div>
        )}

        {error && (
          <div
            role="alert"
            className="rounded-lg px-3 py-2 text-sm"
            style={{ backgroundColor: "var(--status-err-soft)", color: "var(--status-err)" }}
          >
            {error}
          </div>
        )}

        <button
          type="submit"
          disabled={saving}
          className="rounded-lg px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
          style={{ backgroundColor: "var(--accent)" }}
        >
          {saving ? "Saving..." : "Save preferences"}
        </button>
      </form>
    </div>
  );
}
