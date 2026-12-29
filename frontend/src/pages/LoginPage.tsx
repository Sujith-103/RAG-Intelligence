import { Eye, EyeOff, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { BrandLogo } from "../components/BrandLogo";
import { ThemeToggle } from "../components/ThemeToggle";
import { ApiError, api } from "../services/api";
import { useAuthStore } from "../stores/authStore";

export function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const setSession = useAuthStore((s) => s.setSession);
  const navigate = useNavigate();
  const location = useLocation();
  const redirectTo = (location.state as { from?: string } | null)?.from ?? "/";

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setError(null);

    if (!email.trim() || !password) {
      setError("Please enter both your email address and password.");
      return;
    }

    setSubmitting(true);
    try {
      const response = await api.login({ email: email.trim(), password });
      setSession(response);
      navigate(redirectTo, { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to sign in right now.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen" style={{ backgroundColor: "var(--bg-app)" }}>
      <div
        className="auth-grid-bg hidden flex-1 flex-col justify-between border-r p-10 lg:flex"
        style={{ borderColor: "var(--border-subtle)" }}
      >
        <BrandLogo />
        <div className="max-w-md space-y-4">
          <div
            className="inline-flex items-center gap-2 rounded-full px-3 py-1 text-xs font-medium"
            style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent-text)" }}
          >
            <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
            Permission-aware RAG architecture
          </div>
          <h2 className="text-3xl font-semibold tracking-tight" style={{ color: "var(--text-primary)" }}>
            Grounded answers backed by verifiable sources.
          </h2>
          <p className="text-sm leading-relaxed" style={{ color: "var(--text-secondary)" }}>
            Ingest documents and websites, inspect dense vs. keyword vs. hybrid retrieval with
            Reciprocal Rank Fusion, and evaluate RAG quality with full user-level isolation.
          </p>
        </div>
        <p className="text-xs" style={{ color: "var(--text-muted)" }}>
          Phase 1 Foundation · FastAPI · PostgreSQL + pgvector · React + TypeScript
        </p>
      </div>

      <div className="flex flex-1 flex-col justify-between p-6 md:p-10">
        <div className="flex items-center justify-between">
          <div className="lg:hidden">
            <BrandLogo />
          </div>
          <div className="ml-auto">
            <ThemeToggle />
          </div>
        </div>

        <div className="mx-auto w-full max-w-sm">
          <div className="mb-6 space-y-1.5">
            <h1 className="text-2xl font-semibold tracking-tight" style={{ color: "var(--text-primary)" }}>
              Sign in
            </h1>
            <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
              Enter your credentials to access your knowledge workspace.
            </p>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            {error && (
              <div
                role="alert"
                className="rounded-lg border px-3.5 py-2.5 text-sm"
                style={{
                  backgroundColor: "var(--status-err-soft)",
                  borderColor: "var(--status-err)",
                  color: "var(--status-err)",
                }}
              >
                {error}
              </div>
            )}

            <div className="space-y-1.5">
              <label htmlFor="login-email" className="block text-xs font-medium" style={{ color: "var(--text-secondary)" }}>
                Email address
              </label>
              <input
                id="login-email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                className="w-full rounded-lg border px-3.5 py-2.5 text-sm transition-colors"
                style={{
                  backgroundColor: "var(--bg-surface)",
                  borderColor: "var(--border-strong)",
                  color: "var(--text-primary)",
                }}
              />
            </div>

            <div className="space-y-1.5">
              <label htmlFor="login-password" className="block text-xs font-medium" style={{ color: "var(--text-secondary)" }}>
                Password
              </label>
              <div className="relative">
                <input
                  id="login-password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  className="w-full rounded-lg border px-3.5 py-2.5 pr-10 text-sm transition-colors"
                  style={{
                    backgroundColor: "var(--bg-surface)",
                    borderColor: "var(--border-strong)",
                    color: "var(--text-primary)",
                  }}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute inset-y-0 right-0 flex items-center px-3"
                  style={{ color: "var(--text-muted)" }}
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-lg px-4 py-2.5 text-sm font-medium text-white transition-opacity disabled:opacity-60"
              style={{ backgroundColor: "var(--accent)" }}
            >
              {submitting ? "Signing in..." : "Sign in"}
            </button>
          </form>

          <p className="mt-6 text-center text-sm" style={{ color: "var(--text-secondary)" }}>
            New to RAG Intelligence?{" "}
            <Link to="/register" className="font-medium underline-offset-4 hover:underline" style={{ color: "var(--accent-text)" }}>
              Create an account
            </Link>
          </p>
        </div>

        <div />
      </div>
    </div>
  );
}
