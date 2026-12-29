import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  ArrowRight,
  BarChart3,
  BookOpen,
  Cpu,
  Database,
  MessageSquareText,
  RefreshCw,
  SearchCode,
} from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../services/api";
import { useAuthStore } from "../stores/authStore";

const ROADMAP_MODULES = [
  {
    phase: "Live · Phase 2",
    title: "Knowledge Base & Ingestion",
    description: "Manage knowledge bases and upload PDF, DOCX, TXT, or Markdown files with validation and status tracking.",
    to: "/knowledge-base",
    icon: BookOpen,
  },
  {
    phase: "Live · Phase 3",
    title: "Retrieval Playground",
    description: "Compare pgvector dense search, PostgreSQL FTS keyword search, and hybrid RRF rankings.",
    to: "/playground",
    icon: SearchCode,
  },
  {
    phase: "Live · Phase 4",
    title: "Citation-Grounded Assistant",
    description: "Streaming answers via Groq (with Ollama/OpenAI adapters) and clickable source excerpts.",
    to: "/assistant",
    icon: MessageSquareText,
  },
  {
    phase: "Phase 6",
    title: "Evaluation Dashboard",
    description: "Measure Precision@K, Recall@K, MRR, Hit Rate@K, citation coverage, and latency.",
    to: "/evaluation",
    icon: BarChart3,
  },
];

export function DashboardPage() {
  const user = useAuthStore((s) => s.user);
  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: api.getHealth,
    retry: 1,
  });

  const health = healthQuery.data;
  const dbUp = health?.database.status === "up";

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight" style={{ color: "var(--text-primary)" }}>
            Welcome back, {user?.full_name.split(" ")[0] ?? "Engineer"}
          </h2>
          <p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>
            Phase 1 foundation is active. Live service diagnostics appear below.
          </p>
        </div>
        <button
          type="button"
          onClick={() => healthQuery.refetch()}
          className="inline-flex items-center gap-2 self-start rounded-lg border px-3 py-2 text-xs font-medium transition-colors"
          style={{
            backgroundColor: "var(--bg-surface)",
            borderColor: "var(--border-subtle)",
            color: "var(--text-secondary)",
          }}
        >
          <RefreshCw className={`h-3.5 w-3.5 ${healthQuery.isFetching ? "animate-spin" : ""}`} />
          Refresh health
        </button>
      </div>

      {/* Live Health Cards */}
      <div className="grid gap-4 md:grid-cols-3">
        <div className="surface-card rounded-xl p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium" style={{ color: "var(--text-muted)" }}>
              Backend API
            </span>
            <Activity className="h-4 w-4" style={{ color: "var(--accent-text)" }} aria-hidden="true" />
          </div>
          <div className="mt-3 text-xl font-semibold" style={{ color: "var(--text-primary)" }}>
            {healthQuery.isLoading ? "Checking..." : healthQuery.isError ? "Unreachable" : `v${health?.version}`}
          </div>
          <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
            {healthQuery.isError
              ? "Start FastAPI on port 8000 to inspect live status."
              : `Environment: ${health?.environment ?? "—"}`}
          </p>
        </div>

        <div className="surface-card rounded-xl p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium" style={{ color: "var(--text-muted)" }}>
              PostgreSQL + pgvector
            </span>
            <Database
              className="h-4 w-4"
              style={{ color: dbUp ? "var(--status-ok)" : "var(--status-warn)" }}
              aria-hidden="true"
            />
          </div>
          <div className="mt-3 text-xl font-semibold" style={{ color: "var(--text-primary)" }}>
            {healthQuery.isLoading ? "Checking..." : healthQuery.isError ? "Unknown" : dbUp ? "Connected" : "Offline"}
          </div>
          <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
            {dbUp
              ? `pgvector: ${health?.database.pgvector_available ? "enabled" : "not detected"} · ${health?.database.latency_ms ?? 0} ms`
              : "Start Docker Compose when ready to enable persistence."}
          </p>
        </div>

        <div className="surface-card rounded-xl p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium" style={{ color: "var(--text-muted)" }}>
              Provider Configuration
            </span>
            <Cpu className="h-4 w-4" style={{ color: "var(--accent-text)" }} aria-hidden="true" />
          </div>
          <div className="mt-3 text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
            <span className="font-mono">{health?.providers.embedding_model ?? "BAAI/bge-small-en-v1.5"}</span>
          </div>
          <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
            LLM: <span className="font-mono">{health?.providers.llm_provider ?? "groq"}</span> (
            {health?.providers.llm_configured ? "configured" : "key optional until Phase 4"})
          </p>
        </div>
      </div>

      {/* Upcoming Modules */}
      <div className="space-y-3">
        <h3 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
          Implementation Roadmap Modules
        </h3>
        <div className="grid gap-4 md:grid-cols-2">
          {ROADMAP_MODULES.map(({ phase, title, description, to, icon: Icon }) => (
            <Link
              key={to}
              to={to}
              className="surface-card group flex flex-col justify-between rounded-xl p-5 transition-colors hover:border-indigo-500/40"
            >
              <div>
                <div className="flex items-center justify-between">
                  <div
                    className="flex h-9 w-9 items-center justify-center rounded-lg"
                    style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent-text)" }}
                  >
                    <Icon className="h-4 w-4" aria-hidden="true" />
                  </div>
                  <span
                    className="rounded-full px-2.5 py-0.5 font-mono text-[11px]"
                    style={{
                      backgroundColor: "var(--bg-elevated)",
                      color: "var(--text-muted)",
                      border: "1px solid var(--border-subtle)",
                    }}
                  >
                    {phase}
                  </span>
                </div>
                <h4 className="mt-4 text-base font-semibold" style={{ color: "var(--text-primary)" }}>
                  {title}
                </h4>
                <p className="mt-1.5 text-sm leading-relaxed" style={{ color: "var(--text-secondary)" }}>
                  {description}
                </p>
              </div>
              <div
                className="mt-4 inline-flex items-center gap-1.5 text-xs font-medium"
                style={{ color: "var(--accent-text)" }}
              >
                Preview module
                <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" />
              </div>
            </Link>
          ))}
        </div>
      </div>
    </div>
  );
}
