import { useMutation, useQuery } from "@tanstack/react-query";
import { AlertCircle, Clock, FileText, Hash, Search, SearchCode } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import type { RetrievalResponse, RetrievalStrategy } from "../types/api";

const STRATEGIES: Array<{ value: RetrievalStrategy; label: string; hint: string }> = [
  { value: "hybrid", label: "Hybrid (RRF)", hint: "Semantic + keyword fused" },
  { value: "dense", label: "Dense", hint: "pgvector cosine similarity" },
  { value: "keyword", label: "Keyword", hint: "PostgreSQL full-text search" },
];

export function RetrievalPlaygroundPage() {
  const accessToken = useAuthStore((s) => s.accessToken);
  const [selectedKbId, setSelectedKbId] = useState("");
  const [query, setQuery] = useState("");
  const [strategy, setStrategy] = useState<RetrievalStrategy>("hybrid");
  const [topK, setTopK] = useState(5);
  const [threshold, setThreshold] = useState(0.0);
  const [rerank, setRerank] = useState(false);
  const [mmrDiversity, setMmrDiversity] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [lastResult, setLastResult] = useState<RetrievalResponse | null>(null);

  const kbQuery = useQuery({
    queryKey: ["knowledge-bases"],
    queryFn: () => api.listKnowledgeBases(accessToken!),
    enabled: Boolean(accessToken),
  });

  const kbs = kbQuery.data?.items ?? [];

  useEffect(() => {
    if (!selectedKbId && kbs.length > 0) {
      setSelectedKbId(kbs[0].id);
    }
  }, [kbs, selectedKbId]);

  const searchMutation = useMutation({
    mutationFn: () =>
      api.searchKnowledgeBase(accessToken!, selectedKbId, {
        query: query.trim(),
        strategy,
        top_k: topK,
        similarity_threshold: strategy === "keyword" ? undefined : threshold,
        rerank,
        mmr_diversity: mmrDiversity,
      }),
    onSuccess: (response) => {
      setLastResult(response);
      setValidationError(null);
    },
  });

  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedKbId) {
      setValidationError("Select a knowledge base before searching.");
      return;
    }
    if (!query.trim()) {
      setValidationError("Enter a search query.");
      return;
    }
    setValidationError(null);
    searchMutation.mutate();
  };

  const activeError =
    validationError ||
    (searchMutation.isError
      ? searchMutation.error instanceof ApiError
        ? searchMutation.error.message
        : "Retrieval request failed."
      : null);

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-semibold tracking-tight" style={{ color: "var(--text-primary)" }}>
          Retrieval Playground
        </h2>
        <p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>
          Inspect ranked chunks across dense vector search, PostgreSQL full-text search, and
          hybrid Reciprocal Rank Fusion without LLM generation.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="surface-card space-y-5 rounded-2xl p-5 md:p-6">
        <div className="grid gap-4 md:grid-cols-2">
          <div className="space-y-1.5">
            <label htmlFor="pg-kb" className="block text-xs font-medium" style={{ color: "var(--text-secondary)" }}>
              Knowledge base
            </label>
            <select
              id="pg-kb"
              value={selectedKbId}
              onChange={(e) => setSelectedKbId(e.target.value)}
              disabled={kbs.length === 0}
              className="w-full rounded-lg border px-3 py-2 text-sm"
              style={{
                backgroundColor: "var(--bg-elevated)",
                borderColor: "var(--border-strong)",
                color: "var(--text-primary)",
              }}
            >
              {kbs.length === 0 ? (
                <option value="">No knowledge bases available</option>
              ) : (
                kbs.map((kb) => (
                  <option key={kb.id} value={kb.id}>
                    {kb.name} ({kb.document_count} docs)
                  </option>
                ))
              )}
            </select>
            {kbs.length === 0 && !kbQuery.isLoading && (
              <p className="text-xs" style={{ color: "var(--text-muted)" }}>
                Create a knowledge base and upload documents in{" "}
                <Link to="/knowledge-base" className="underline" style={{ color: "var(--accent-text)" }}>
                  Knowledge Base
                </Link>{" "}
                first.
              </p>
            )}
          </div>

          <fieldset className="space-y-1.5">
            <legend className="text-xs font-medium" style={{ color: "var(--text-secondary)" }}>
              Retrieval strategy
            </legend>
            <div className="grid grid-cols-3 gap-2">
              {STRATEGIES.map((opt) => {
                const active = strategy === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    aria-pressed={active}
                    title={opt.hint}
                    onClick={() => setStrategy(opt.value)}
                    className="rounded-lg border px-2.5 py-2 text-xs font-medium transition-colors"
                    style={{
                      backgroundColor: active ? "var(--accent-soft)" : "var(--bg-elevated)",
                      borderColor: active ? "var(--accent)" : "var(--border-subtle)",
                      color: active ? "var(--accent-text)" : "var(--text-secondary)",
                    }}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>
          </fieldset>
        </div>

        <div className="space-y-1.5">
          <label htmlFor="pg-query" className="block text-xs font-medium" style={{ color: "var(--text-secondary)" }}>
            Search query
          </label>
          <div className="flex flex-col gap-2.5 sm:flex-row">
            <div className="relative flex-1">
              <Search
                className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2"
                style={{ color: "var(--text-muted)" }}
                aria-hidden="true"
              />
              <input
                id="pg-query"
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Ask a technical question or search exact keywords..."
                className="w-full rounded-lg border py-2.5 pr-3.5 pl-10 text-sm"
                style={{
                  backgroundColor: "var(--bg-elevated)",
                  borderColor: "var(--border-strong)",
                  color: "var(--text-primary)",
                }}
              />
            </div>
            <button
              type="submit"
              disabled={searchMutation.isPending || kbs.length === 0}
              className="inline-flex shrink-0 items-center justify-center gap-2 rounded-lg px-5 py-2.5 text-sm font-medium text-white disabled:opacity-60"
              style={{ backgroundColor: "var(--accent)" }}
            >
              <SearchCode className="h-4 w-4" aria-hidden="true" />
              {searchMutation.isPending ? "Searching..." : "Run search"}
            </button>
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1">
            <label htmlFor="pg-topk" className="block text-xs font-medium" style={{ color: "var(--text-secondary)" }}>
              Top-K results ({topK})
            </label>
            <input
              id="pg-topk"
              type="range"
              min={1}
              max={20}
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="w-full accent-indigo-500"
            />
          </div>

          {strategy !== "keyword" && (
            <div className="space-y-1">
              <label htmlFor="pg-threshold" className="block text-xs font-medium" style={{ color: "var(--text-secondary)" }}>
                Similarity threshold ({threshold.toFixed(2)})
              </label>
              <input
                id="pg-threshold"
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={threshold}
                onChange={(e) => setThreshold(Number(e.target.value))}
                className="w-full accent-indigo-500"
              />
            </div>
          )}
        </div>

        <div className="flex flex-wrap gap-3 text-xs">
          <label
            className="inline-flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-1.5"
            style={{
              backgroundColor: "var(--bg-elevated)",
              borderColor: "var(--border-subtle)",
              color: "var(--text-primary)",
            }}
          >
            <input
              type="checkbox"
              checked={rerank}
              onChange={(e) => setRerank(e.target.checked)}
              className="accent-indigo-500"
            />
            <span>Enable reranking</span>
          </label>
          <label
            className="inline-flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-1.5"
            style={{
              backgroundColor: "var(--bg-elevated)",
              borderColor: "var(--border-subtle)",
              color: "var(--text-primary)",
            }}
          >
            <input
              type="checkbox"
              checked={mmrDiversity}
              onChange={(e) => setMmrDiversity(e.target.checked)}
              className="accent-indigo-500"
            />
            <span>MMR diversity</span>
          </label>
        </div>

        {activeError && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-lg border px-3.5 py-2.5 text-sm"
            style={{
              backgroundColor: "var(--status-err-soft)",
              borderColor: "var(--status-err)",
              color: "var(--status-err)",
            }}
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{activeError}</span>
          </div>
        )}
      </form>

      {/* Results */}
      {lastResult && (
        <section aria-label="Retrieval results" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs" style={{ color: "var(--text-secondary)" }}>
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold" style={{ color: "var(--text-primary)" }}>
                {lastResult.result_count} {lastResult.result_count === 1 ? "result" : "results"}
              </span>
              <span
                className="rounded-full px-2 py-0.5 font-mono uppercase"
                style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent-text)" }}
              >
                {lastResult.strategy}
              </span>
              {typeof lastResult.metadata.dense_candidates === "number" && (
                <span>
                  dense: {lastResult.metadata.dense_candidates} · keyword:{" "}
                  {String(lastResult.metadata.keyword_candidates ?? 0)}
                </span>
              )}
              {lastResult.metadata.reranked === true && (
                <span
                  className="rounded-full px-2 py-0.5 font-mono"
                  style={{ backgroundColor: "var(--bg-elevated)", color: "var(--status-ok)" }}
                >
                  reranked ({String(lastResult.metadata.reranker ?? "active")})
                </span>
              )}
              {lastResult.metadata.mmr_applied === true && (
                <span
                  className="rounded-full px-2 py-0.5 font-mono"
                  style={{ backgroundColor: "var(--bg-elevated)", color: "var(--accent-text)" }}
                >
                  mmr
                </span>
              )}
            </div>
            <span className="inline-flex items-center gap-1 font-mono" style={{ color: "var(--text-muted)" }}>
              <Clock className="h-3.5 w-3.5" aria-hidden="true" />
              {lastResult.latency_ms.toFixed(1)} ms
            </span>
          </div>

          {lastResult.results.length === 0 ? (
            <div className="surface-card rounded-2xl px-6 py-12 text-center">
              <Search className="mx-auto h-7 w-7" style={{ color: "var(--text-muted)" }} />
              <h3 className="mt-3 text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
                No matching chunks found
              </h3>
              <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
                Try broadening your query, switching strategy, or lowering the similarity threshold.
              </p>
            </div>
          ) : (
            <ol className="space-y-3">
              {lastResult.results.map((item, idx) => {
                const strategyRanks = item.metadata.strategy_ranks as
                  | Record<string, number>
                  | undefined;
                return (
                  <li key={item.chunk_id} className="surface-card rounded-xl p-5">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className="rounded px-1.5 py-0.5 font-mono font-semibold"
                          style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent-text)" }}
                        >
                          #{idx + 1}
                        </span>
                        <span
                          className="inline-flex items-center gap-1 font-medium"
                          style={{ color: "var(--text-primary)" }}
                        >
                          <FileText className="h-3.5 w-3.5" style={{ color: "var(--text-muted)" }} />
                          {item.source_filename}
                        </span>
                        {item.page_number !== null && (
                          <span style={{ color: "var(--text-muted)" }}>Page {item.page_number}</span>
                        )}
                        {item.section_heading && (
                          <span style={{ color: "var(--text-secondary)" }}>
                            · {item.section_heading}
                          </span>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center gap-2 font-mono">
                        {strategyRanks && (
                          <span style={{ color: "var(--text-muted)" }}>
                            {Object.entries(strategyRanks)
                              .map(([src, rank]) => `${src} #${rank}`)
                              .join(" · ")}
                          </span>
                        )}
                        <span
                          className="rounded-full px-2 py-0.5 font-medium"
                          style={{ backgroundColor: "var(--bg-elevated)", color: "var(--status-ok)" }}
                        >
                          score {item.score.toFixed(4)}
                        </span>
                      </div>
                    </div>

                    <p
                      className="mt-3 whitespace-pre-wrap text-sm leading-relaxed"
                      style={{ color: "var(--text-primary)" }}
                    >
                      {item.content}
                    </p>

                    <div
                      className="mt-3 flex flex-wrap items-center gap-3 text-[11px] font-mono"
                      style={{ color: "var(--text-muted)" }}
                    >
                      <span className="inline-flex items-center gap-1">
                        <Hash className="h-3 w-3" />
                        chunk {item.chunk_index + 1}
                      </span>
                      <span>~{item.token_count} tok</span>
                      {item.distance !== null && <span>dist {item.distance.toFixed(4)}</span>}
                    </div>
                  </li>
                );
              })}
            </ol>
          )}
        </section>
      )}
    </div>
  );
}
