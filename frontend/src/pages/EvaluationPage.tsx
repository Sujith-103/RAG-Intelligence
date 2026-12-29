import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertCircle,
  BarChart3,
  CheckCircle2,
  Database,
  Download,
  Play,
  Plus,
  StopCircle,
  Trash2,
  Upload,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ApiError, api } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import { useToastStore } from "../stores/toastStore";
import type {
  AnswerMode,
  EvaluationDataset,
  EvaluationMetricAggregate,
  EvaluationRun,
  RetrievalStrategy,
} from "../types/api";

function getMetricMean(run: EvaluationRun | null | undefined, key: string): number | null {
  if (!run?.metrics_json) return null;
  const entry = run.metrics_json[key] as EvaluationMetricAggregate | undefined;
  return typeof entry?.mean === "number" ? entry.mean : null;
}

function fmtMetric(value: number | null): string {
  return value === null ? "—" : value.toFixed(3);
}

const STATUS_STYLE: Record<string, { bg: string; color: string }> = {
  completed: { bg: "var(--status-ok-soft)", color: "var(--status-ok)" },
  failed: { bg: "var(--status-err-soft)", color: "var(--status-err)" },
  running: { bg: "var(--accent-soft)", color: "var(--accent-text)" },
  pending: { bg: "var(--status-warn-soft)", color: "var(--status-warn)" },
  cancelled: { bg: "var(--bg-elevated)", color: "var(--text-muted)" },
};

export function EvaluationPage() {
  const accessToken = useAuthStore((s) => s.accessToken);
  const pushToast = useToastStore((s) => s.push);
  const queryClient = useQueryClient();

  // Dataset management state
  const [newDsName, setNewDsName] = useState("");
  const [newDsDesc, setNewDsDesc] = useState("");
  const [newDsKbId, setNewDsKbId] = useState("");
  const [selectedDatasetId, setSelectedDatasetId] = useState("");
  const [newQuestion, setNewQuestion] = useState("");
  const [newExpectedAnswer, setNewExpectedAnswer] = useState("");
  const [importFormat, setImportFormat] = useState<"json" | "jsonl">("json");
  const [importText, setImportText] = useState("");
  const [deleteDsTarget, setDeleteDsTarget] = useState<EvaluationDataset | null>(null);

  // Run config state
  const [runStrategy, setRunStrategy] = useState<RetrievalStrategy>("hybrid");
  const [runTopK, setRunTopK] = useState(5);
  const [runRerank, setRunRerank] = useState(false);
  const [runMmr, setRunMmr] = useState(false);
  const [runGenAnswers, setRunGenAnswers] = useState(false);
  const [runAnswerMode, setRunAnswerMode] = useState<AnswerMode>("detailed");
  const [confirmRunOpen, setConfirmRunOpen] = useState(false);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);

  const overviewQuery = useQuery({
    queryKey: ["eval-overview"],
    queryFn: () => api.getEvaluationOverview(accessToken!),
    enabled: Boolean(accessToken),
  });

  const kbQuery = useQuery({
    queryKey: ["knowledge-bases"],
    queryFn: () => api.listKnowledgeBases(accessToken!),
    enabled: Boolean(accessToken),
  });

  const datasetsQuery = useQuery({
    queryKey: ["eval-datasets"],
    queryFn: () => api.listEvaluationDatasets(accessToken!, 1, 50),
    enabled: Boolean(accessToken),
  });

  const datasetDetailQuery = useQuery({
    queryKey: ["eval-dataset", selectedDatasetId],
    queryFn: () => api.getEvaluationDataset(accessToken!, selectedDatasetId),
    enabled: Boolean(accessToken && selectedDatasetId),
  });

  const runsQuery = useQuery({
    queryKey: ["eval-runs"],
    queryFn: () => api.listEvaluationRuns(accessToken!, 1, 20),
    enabled: Boolean(accessToken),
    refetchInterval: (q) =>
      q.state.data?.items.some((r) => r.status === "pending" || r.status === "running")
        ? 2000
        : false,
  });

  const resultsQuery = useQuery({
    queryKey: ["eval-run-results", selectedRunId],
    queryFn: () => api.getEvaluationRunResults(accessToken!, selectedRunId!, 1, 50),
    enabled: Boolean(accessToken && selectedRunId),
  });

  const kbs = kbQuery.data?.items ?? [];
  const datasets = datasetsQuery.data?.items ?? [];
  const runs = runsQuery.data?.items ?? [];
  const overview = overviewQuery.data;
  const latestCompleted = useMemo(
    () => runs.find((r) => r.status === "completed") ?? null,
    [runs],
  );

  useEffect(() => {
    if (!selectedDatasetId && datasets.length > 0) {
      setSelectedDatasetId(datasets[0].id);
    }
  }, [datasets, selectedDatasetId]);

  useEffect(() => {
    if (!newDsKbId && kbs.length > 0) {
      setNewDsKbId(kbs[0].id);
    }
  }, [kbs, newDsKbId]);

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: ["eval-overview"] });
    void queryClient.invalidateQueries({ queryKey: ["eval-datasets"] });
    void queryClient.invalidateQueries({ queryKey: ["eval-runs"] });
    if (selectedDatasetId) {
      void queryClient.invalidateQueries({ queryKey: ["eval-dataset", selectedDatasetId] });
    }
  };

  const createDsMutation = useMutation({
    mutationFn: () =>
      api.createEvaluationDataset(accessToken!, {
        name: newDsName.trim(),
        description: newDsDesc.trim() || null,
        knowledge_base_id: newDsKbId || null,
      }),
    onSuccess: (created) => {
      setNewDsName("");
      setNewDsDesc("");
      setSelectedDatasetId(created.id);
      invalidateAll();
      pushToast("Evaluation dataset created.", "success");
    },
    onError: (err) => {
      pushToast(err instanceof ApiError ? err.message : "Could not create dataset.", "error");
    },
  });

  const deleteDsMutation = useMutation({
    mutationFn: (ds: EvaluationDataset) => api.deleteEvaluationDataset(accessToken!, ds.id),
    onSuccess: (_data, ds) => {
      if (selectedDatasetId === ds.id) setSelectedDatasetId("");
      setDeleteDsTarget(null);
      invalidateAll();
      pushToast("Dataset deleted.", "success");
    },
    onError: (err) => {
      setDeleteDsTarget(null);
      pushToast(err instanceof ApiError ? err.message : "Could not delete dataset.", "error");
    },
  });

  const addCaseMutation = useMutation({
    mutationFn: () =>
      api.addEvaluationCase(accessToken!, selectedDatasetId, {
        question: newQuestion.trim(),
        expected_answer: newExpectedAnswer.trim() || null,
      }),
    onSuccess: () => {
      setNewQuestion("");
      setNewExpectedAnswer("");
      invalidateAll();
      pushToast("Test case added.", "success");
    },
    onError: (err) => {
      pushToast(err instanceof ApiError ? err.message : "Could not add test case.", "error");
    },
  });

  const importMutation = useMutation({
    mutationFn: () =>
      api.importEvaluationCases(accessToken!, selectedDatasetId, {
        format: importFormat,
        content: importText,
      }),
    onSuccess: (res) => {
      setImportText("");
      invalidateAll();
      pushToast(`Imported ${res.imported_count} test cases.`, "success");
    },
    onError: (err) => {
      pushToast(err instanceof ApiError ? err.message : "Import failed.", "error");
    },
  });

  const runMutation = useMutation({
    mutationFn: () =>
      api.startEvaluationRun(accessToken!, {
        dataset_id: selectedDatasetId,
        knowledge_base_id:
          datasetDetailQuery.data?.dataset.knowledge_base_id ?? (newDsKbId || null),
        strategy: runStrategy,
        top_k: runTopK,
        rerank: runRerank,
        mmr_diversity: runMmr,
        generate_answers: runGenAnswers,
        answer_mode: runAnswerMode,
      }),
    onSuccess: (run) => {
      setConfirmRunOpen(false);
      setSelectedRunId(run.id);
      invalidateAll();
      pushToast(`Evaluation run started (${run.strategy}).`, "success");
    },
    onError: (err) => {
      setConfirmRunOpen(false);
      pushToast(err instanceof ApiError ? err.message : "Could not start run.", "error");
    },
  });

  const cancelRunMutation = useMutation({
    mutationFn: (runId: string) => api.cancelEvaluationRun(accessToken!, runId),
    onSuccess: () => {
      invalidateAll();
      pushToast("Cancellation requested.", "success");
    },
  });

  const handleExport = async (fmt: "json" | "jsonl") => {
    if (!accessToken || !selectedDatasetId) return;
    try {
      const text = await api.exportEvaluationCases(accessToken, selectedDatasetId, fmt);
      const blob = new Blob([text], { type: fmt === "json" ? "application/json" : "text/plain" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `eval-dataset-${selectedDatasetId}.${fmt}`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : "Export failed.", "error");
    }
  };

  // Real chart data derived strictly from persisted completed runs
  const chartData = useMemo(
    () =>
      runs
        .filter((r) => r.status === "completed")
        .slice(0, 8)
        .reverse()
        .map((r, idx) => ({
          label: `#${idx + 1} ${r.strategy}`,
          precision: getMetricMean(r, "doc_precision_at_k") ?? 0,
          recall: getMetricMean(r, "doc_recall_at_k") ?? 0,
          mrr: getMetricMean(r, "doc_mrr") ?? 0,
          ndcg: getMetricMean(r, "doc_ndcg_at_k") ?? 0,
        })),
    [runs],
  );

  const selectedDataset = datasetDetailQuery.data?.dataset;

  return (
    <div className="space-y-6">
      <div>
        <h2
          className="text-2xl font-semibold tracking-tight"
          style={{ color: "var(--text-primary)" }}
        >
          Evaluation & Benchmarking
        </h2>
        <p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>
          Manage ground-truth datasets, run dense/keyword/hybrid evaluations, and compare persisted
          ranking and citation metrics without fabricated numbers.
        </p>
      </div>

      {/* Overview cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[
          { label: "Datasets", value: overview?.total_datasets ?? 0, icon: Database },
          { label: "Total runs", value: overview?.total_runs ?? 0, icon: Activity },
          { label: "Completed", value: overview?.completed_runs ?? 0, icon: CheckCircle2 },
          { label: "Failed", value: overview?.failed_runs ?? 0, icon: AlertCircle },
        ].map(({ label, value, icon: Icon }) => (
          <div key={label} className="surface-card flex items-center justify-between rounded-xl p-4">
            <div>
              <div className="text-xs font-medium" style={{ color: "var(--text-muted)" }}>
                {label}
              </div>
              <div
                className="mt-1 text-2xl font-semibold tabular-nums"
                style={{ color: "var(--text-primary)" }}
              >
                {overviewQuery.isLoading ? "…" : value}
              </div>
            </div>
            <div
              className="flex h-10 w-10 items-center justify-center rounded-lg"
              style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent-text)" }}
            >
              <Icon className="h-5 w-5" aria-hidden="true" />
            </div>
          </div>
        ))}
      </div>

      {/* Latest Completed Run Metric Cards */}
      <section className="surface-card rounded-2xl p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
            Latest Completed Run Metrics (Document-Level)
          </h3>
          {latestCompleted && (
            <span className="font-mono text-xs" style={{ color: "var(--text-muted)" }}>
              {latestCompleted.strategy} · top-{latestCompleted.top_k}
              {latestCompleted.reranker_enabled ? " · rerank" : ""}
            </span>
          )}
        </div>
        {!latestCompleted ? (
          <p className="mt-3 text-xs" style={{ color: "var(--text-muted)" }}>
            No completed evaluation runs yet. Create a dataset and run an evaluation below to see
            measured metrics.
          </p>
        ) : (
          <div className="mt-4 grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
            {[
              { label: "Precision@K", val: getMetricMean(latestCompleted, "doc_precision_at_k") },
              { label: "Recall@K", val: getMetricMean(latestCompleted, "doc_recall_at_k") },
              { label: "MRR", val: getMetricMean(latestCompleted, "doc_mrr") },
              { label: "Hit Rate@K", val: getMetricMean(latestCompleted, "doc_hit_rate_at_k") },
              { label: "nDCG@K", val: getMetricMean(latestCompleted, "doc_ndcg_at_k") },
              { label: "Citation Cov.", val: getMetricMean(latestCompleted, "citation_coverage") },
            ].map(({ label, val }) => (
              <div
                key={label}
                className="rounded-lg border p-3"
                style={{
                  backgroundColor: "var(--bg-elevated)",
                  borderColor: "var(--border-subtle)",
                }}
              >
                <div className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                  {label}
                </div>
                <div
                  className="mt-1 font-mono text-lg font-semibold tabular-nums"
                  style={{ color: "var(--text-primary)" }}
                >
                  {fmtMetric(val)}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Recharts Comparison */}
      <section className="surface-card rounded-2xl p-5">
        <div className="flex items-center gap-2">
          <BarChart3 className="h-4 w-4" style={{ color: "var(--accent-text)" }} />
          <h3 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
            Retrieval Strategy Comparison
          </h3>
        </div>
        {chartData.length === 0 ? (
          <div className="py-10 text-center text-xs" style={{ color: "var(--text-muted)" }}>
            Charts appear automatically once at least one evaluation run completes.
          </div>
        ) : (
          <div className="mt-4 h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                <YAxis domain={[0, 1]} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="precision" name="Precision@K" fill="#6366f1" radius={[4, 4, 0, 0]} />
                <Bar dataKey="recall" name="Recall@K" fill="#10b981" radius={[4, 4, 0, 0]} />
                <Bar dataKey="mrr" name="MRR" fill="#f59e0b" radius={[4, 4, 0, 0]} />
                <Bar dataKey="ndcg" name="nDCG@K" fill="#8b5cf6" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </section>

      {/* Dataset Management & Run Launcher */}
      <div className="grid gap-6 lg:grid-cols-2">
        <section className="surface-card space-y-4 rounded-2xl p-5">
          <h3 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
            Datasets & Test Cases
          </h3>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (newDsName.trim()) createDsMutation.mutate();
            }}
            className="grid gap-2 sm:grid-cols-3"
          >
            <input
              type="text"
              value={newDsName}
              onChange={(e) => setNewDsName(e.target.value)}
              placeholder="New dataset name"
              aria-label="Dataset name"
              className="rounded-lg border px-3 py-2 text-xs sm:col-span-2"
              style={{
                backgroundColor: "var(--bg-elevated)",
                borderColor: "var(--border-strong)",
                color: "var(--text-primary)",
              }}
            />
            <button
              type="submit"
              disabled={!newDsName.trim() || createDsMutation.isPending}
              className="inline-flex items-center justify-center gap-1 rounded-lg px-3 py-2 text-xs font-medium text-white disabled:opacity-60"
              style={{ backgroundColor: "var(--accent)" }}
            >
              <Plus className="h-3.5 w-3.5" /> Create
            </button>
          </form>

          {datasets.length === 0 ? (
            <p className="text-xs" style={{ color: "var(--text-muted)" }}>
              No evaluation datasets yet.
            </p>
          ) : (
            <div className="space-y-2">
              {datasets.map((ds) => (
                <div
                  key={ds.id}
                  className="flex items-center justify-between rounded-lg border px-3 py-2 text-xs"
                  style={{
                    backgroundColor:
                      selectedDatasetId === ds.id ? "var(--accent-soft)" : "var(--bg-elevated)",
                    borderColor:
                      selectedDatasetId === ds.id ? "var(--accent)" : "var(--border-subtle)",
                  }}
                >
                  <button
                    type="button"
                    onClick={() => setSelectedDatasetId(ds.id)}
                    className="min-w-0 flex-1 text-left"
                  >
                    <div className="truncate font-medium" style={{ color: "var(--text-primary)" }}>
                      {ds.name}
                    </div>
                    <div style={{ color: "var(--text-muted)" }}>{ds.case_count} cases</div>
                  </button>
                  <button
                    type="button"
                    aria-label={`Delete ${ds.name}`}
                    onClick={() => setDeleteDsTarget(ds)}
                    className="rounded p-1"
                    style={{ color: "var(--status-err)" }}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}

          {selectedDataset && (
            <div className="space-y-3 border-t pt-3" style={{ borderColor: "var(--border-subtle)" }}>
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="font-medium" style={{ color: "var(--text-primary)" }}>
                  Add case to {selectedDataset.name}
                </span>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => void handleExport("json")}
                    className="inline-flex items-center gap-1 rounded border px-2 py-1"
                    style={{ borderColor: "var(--border-subtle)", color: "var(--text-secondary)" }}
                  >
                    <Download className="h-3 w-3" /> JSON
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleExport("jsonl")}
                    className="inline-flex items-center gap-1 rounded border px-2 py-1"
                    style={{ borderColor: "var(--border-subtle)", color: "var(--text-secondary)" }}
                  >
                    <Download className="h-3 w-3" /> JSONL
                  </button>
                </div>
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  if (newQuestion.trim()) addCaseMutation.mutate();
                }}
                className="space-y-2"
              >
                <input
                  type="text"
                  value={newQuestion}
                  onChange={(e) => setNewQuestion(e.target.value)}
                  placeholder="Evaluation question"
                  aria-label="Evaluation question"
                  className="w-full rounded-lg border px-3 py-1.5 text-xs"
                  style={{
                    backgroundColor: "var(--bg-elevated)",
                    borderColor: "var(--border-strong)",
                    color: "var(--text-primary)",
                  }}
                />
                <input
                  type="text"
                  value={newExpectedAnswer}
                  onChange={(e) => setNewExpectedAnswer(e.target.value)}
                  placeholder="Expected reference answer (optional)"
                  aria-label="Expected answer"
                  className="w-full rounded-lg border px-3 py-1.5 text-xs"
                  style={{
                    backgroundColor: "var(--bg-elevated)",
                    borderColor: "var(--border-strong)",
                    color: "var(--text-primary)",
                  }}
                />
                <button
                  type="submit"
                  disabled={!newQuestion.trim() || addCaseMutation.isPending}
                  className="rounded-lg border px-3 py-1.5 text-xs font-medium disabled:opacity-60"
                  style={{ borderColor: "var(--accent)", color: "var(--accent-text)" }}
                >
                  Add test case
                </button>
              </form>

              <div className="space-y-2 border-t pt-3" style={{ borderColor: "var(--border-subtle)" }}>
                <div className="flex items-center justify-between text-xs">
                  <span style={{ color: "var(--text-secondary)" }}>Bulk import</span>
                  <select
                    value={importFormat}
                    onChange={(e) => setImportFormat(e.target.value as "json" | "jsonl")}
                    aria-label="Import format"
                    className="rounded border px-2 py-0.5 text-xs"
                    style={{
                      backgroundColor: "var(--bg-elevated)",
                      borderColor: "var(--border-subtle)",
                      color: "var(--text-primary)",
                    }}
                  >
                    <option value="json">JSON</option>
                    <option value="jsonl">JSONL</option>
                  </select>
                </div>
                <textarea
                  rows={2}
                  value={importText}
                  onChange={(e) => setImportText(e.target.value)}
                  placeholder='[{"question": "What is RRF?"}]'
                  aria-label="Import payload"
                  className="w-full rounded-lg border p-2 font-mono text-[11px]"
                  style={{
                    backgroundColor: "var(--bg-elevated)",
                    borderColor: "var(--border-strong)",
                    color: "var(--text-primary)",
                  }}
                />
                <button
                  type="button"
                  disabled={!importText.trim() || importMutation.isPending}
                  onClick={() => importMutation.mutate()}
                  className="inline-flex items-center gap-1 rounded-lg border px-3 py-1.5 text-xs font-medium disabled:opacity-60"
                  style={{ borderColor: "var(--border-strong)", color: "var(--text-primary)" }}
                >
                  <Upload className="h-3 w-3" /> Import cases
                </button>
              </div>
            </div>
          )}
        </section>

        {/* Run Launcher */}
        <section className="surface-card space-y-4 rounded-2xl p-5">
          <h3 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
            Run Configuration
          </h3>
          <div className="grid gap-3 sm:grid-cols-2 text-xs">
            <label className="space-y-1">
              <span style={{ color: "var(--text-secondary)" }}>Knowledge base</span>
              <select
                value={newDsKbId}
                onChange={(e) => setNewDsKbId(e.target.value)}
                className="w-full rounded-lg border px-2.5 py-2"
                style={{
                  backgroundColor: "var(--bg-elevated)",
                  borderColor: "var(--border-strong)",
                  color: "var(--text-primary)",
                }}
              >
                {kbs.length === 0 ? (
                  <option value="">No knowledge bases</option>
                ) : (
                  kbs.map((kb) => (
                    <option key={kb.id} value={kb.id}>
                      {kb.name}
                    </option>
                  ))
                )}
              </select>
            </label>
            <label className="space-y-1">
              <span style={{ color: "var(--text-secondary)" }}>Strategy</span>
              <select
                value={runStrategy}
                onChange={(e) => setRunStrategy(e.target.value as RetrievalStrategy)}
                className="w-full rounded-lg border px-2.5 py-2"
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
            </label>
            <label className="space-y-1">
              <span style={{ color: "var(--text-secondary)" }}>Top-K ({runTopK})</span>
              <input
                type="range"
                min={1}
                max={20}
                value={runTopK}
                onChange={(e) => setRunTopK(Number(e.target.value))}
                className="mt-2 w-full accent-indigo-500"
              />
            </label>
            <label className="space-y-1">
              <span style={{ color: "var(--text-secondary)" }}>Answer mode</span>
              <select
                value={runAnswerMode}
                onChange={(e) => setRunAnswerMode(e.target.value as AnswerMode)}
                disabled={!runGenAnswers}
                className="w-full rounded-lg border px-2.5 py-2 disabled:opacity-50"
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
            </label>
          </div>
          <div className="flex flex-wrap gap-3 text-xs">
            {[
              { label: "Reranking", checked: runRerank, set: setRunRerank },
              { label: "MMR diversity", checked: runMmr, set: setRunMmr },
              { label: "Generate answers", checked: runGenAnswers, set: setRunGenAnswers },
            ].map((item) => (
              <label
                key={item.label}
                className="inline-flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-1.5"
                style={{
                  backgroundColor: "var(--bg-elevated)",
                  borderColor: "var(--border-subtle)",
                  color: "var(--text-primary)",
                }}
              >
                <input
                  type="checkbox"
                  checked={item.checked}
                  onChange={(e) => item.set(e.target.checked)}
                  className="accent-indigo-500"
                />
                {item.label}
              </label>
            ))}
          </div>
          <button
            type="button"
            disabled={!selectedDatasetId || runMutation.isPending}
            onClick={() => setConfirmRunOpen(true)}
            className="inline-flex items-center gap-2 rounded-lg px-4 py-2 text-xs font-medium text-white disabled:opacity-60"
            style={{ backgroundColor: "var(--accent)" }}
          >
            <Play className="h-3.5 w-3.5" /> Start evaluation run
          </button>
        </section>
      </div>

      {/* Run History & Results */}
      <section className="surface-card rounded-2xl p-5 space-y-4">
        <h3 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
          Run History
        </h3>
        {runs.length === 0 ? (
          <p className="text-xs" style={{ color: "var(--text-muted)" }}>
            No evaluation runs recorded yet.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b" style={{ borderColor: "var(--border-subtle)", color: "var(--text-muted)" }}>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Strategy</th>
                  <th className="py-2 pr-3">Cases</th>
                  <th className="py-2 pr-3">MRR</th>
                  <th className="py-2 pr-3">nDCG@K</th>
                  <th className="py-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((run) => {
                  const st = STATUS_STYLE[run.status] ?? STATUS_STYLE.pending;
                  return (
                    <tr
                      key={run.id}
                      className="border-b last:border-0"
                      style={{ borderColor: "var(--border-subtle)" }}
                    >
                      <td className="py-2 pr-3">
                        <span
                          className="rounded-full px-2 py-0.5 font-medium capitalize"
                          style={{ backgroundColor: st.bg, color: st.color }}
                        >
                          {run.status}
                        </span>
                      </td>
                      <td className="py-2 pr-3 font-mono">
                        {run.strategy} · k={run.top_k}
                      </td>
                      <td className="py-2 pr-3 tabular-nums">
                        {run.completed_cases}/{run.total_cases}
                        {run.failed_cases > 0 ? ` (${run.failed_cases} failed)` : ""}
                      </td>
                      <td className="py-2 pr-3 font-mono">
                        {fmtMetric(getMetricMean(run, "doc_mrr"))}
                      </td>
                      <td className="py-2 pr-3 font-mono">
                        {fmtMetric(getMetricMean(run, "doc_ndcg_at_k"))}
                      </td>
                      <td className="py-2 text-right">
                        <div className="inline-flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => setSelectedRunId(run.id)}
                            className="underline"
                            style={{ color: "var(--accent-text)" }}
                          >
                            Results
                          </button>
                          {(run.status === "pending" || run.status === "running") && (
                            <button
                              type="button"
                              onClick={() => cancelRunMutation.mutate(run.id)}
                              className="inline-flex items-center gap-1 text-[11px]"
                              style={{ color: "var(--status-err)" }}
                            >
                              <StopCircle className="h-3 w-3" /> Cancel
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {selectedRunId && resultsQuery.data && (
          <div className="border-t pt-4" style={{ borderColor: "var(--border-subtle)" }}>
            <h4 className="mb-2 text-xs font-semibold" style={{ color: "var(--text-primary)" }}>
              Per-case results ({resultsQuery.data.total})
            </h4>
            <div className="space-y-2">
              {resultsQuery.data.items.map((res, idx) => (
                <div
                  key={res.id}
                  className="rounded-lg border p-3 text-xs"
                  style={{
                    backgroundColor: "var(--bg-elevated)",
                    borderColor: res.error_message ? "var(--status-err)" : "var(--border-subtle)",
                  }}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono font-medium">Case #{idx + 1}</span>
                    {res.error_message ? (
                      <span style={{ color: "var(--status-err)" }}>{res.error_message}</span>
                    ) : (
                      <span className="font-mono" style={{ color: "var(--text-muted)" }}>
                        P@K {fmtMetric(res.precision_at_k)} · R@K {fmtMetric(res.recall_at_k)} ·
                        MRR {fmtMetric(res.reciprocal_rank)} · nDCG {fmtMetric(res.ndcg_at_k)}
                        {res.retrieval_latency_ms !== null
                          ? ` · ${res.retrieval_latency_ms.toFixed(1)}ms`
                          : ""}
                      </span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      <ConfirmDialog
        open={confirmRunOpen}
        title="Start evaluation run?"
        description={`Execute ${runStrategy.toUpperCase()} (top-${runTopK}${runRerank ? ", rerank" : ""}${runMmr ? ", MMR" : ""}${runGenAnswers ? `, ${runAnswerMode} answers` : ""}) across "${selectedDataset?.name ?? ""}".`}
        confirmLabel="Run evaluation"
        busy={runMutation.isPending}
        onCancel={() => setConfirmRunOpen(false)}
        onConfirm={() => runMutation.mutate()}
      />

      <ConfirmDialog
        open={Boolean(deleteDsTarget)}
        title={`Delete dataset "${deleteDsTarget?.name ?? ""}"?`}
        description="This permanently removes this dataset, its test cases, and associated run history."
        confirmLabel="Delete dataset"
        destructive
        busy={deleteDsMutation.isPending}
        onCancel={() => setDeleteDsTarget(null)}
        onConfirm={() => {
          if (deleteDsTarget) deleteDsMutation.mutate(deleteDsTarget);
        }}
      />
    </div>
  );
}
