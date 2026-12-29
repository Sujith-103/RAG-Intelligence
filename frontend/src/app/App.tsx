import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Suspense, lazy, useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "../components/AppShell";
import { ProtectedRoute } from "../components/ProtectedRoute";
import { ToastViewport } from "../components/ToastViewport";
import { AssistantPage } from "../pages/AssistantPage";
import { DashboardPage } from "../pages/DashboardPage";
import { KnowledgeBaseDetailPage } from "../pages/KnowledgeBaseDetailPage";
import { KnowledgeBasesPage } from "../pages/KnowledgeBasesPage";
import { LoginPage } from "../pages/LoginPage";
import { RegisterPage } from "../pages/RegisterPage";
import { RetrievalPlaygroundPage } from "../pages/RetrievalPlaygroundPage";
import { SettingsPage } from "../pages/SettingsPage";
import { useAuthStore } from "../stores/authStore";
import { useThemeStore } from "../stores/themeStore";

// Code-split Recharts-heavy dashboard so initial SPA load stays lean.
const EvaluationPage = lazy(() =>
  import("../pages/EvaluationPage").then((mod) => ({ default: mod.EvaluationPage })),
);

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      refetchOnWindowFocus: false,
    },
  },
});

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />

      <Route element={<ProtectedRoute />}>
        <Route element={<AppShell />}>
          <Route index element={<DashboardPage />} />
          <Route path="/knowledge-base" element={<KnowledgeBasesPage />} />
          <Route path="/knowledge-base/:kbId" element={<KnowledgeBaseDetailPage />} />
          <Route path="/playground" element={<RetrievalPlaygroundPage />} />
          <Route path="/assistant" element={<AssistantPage />} />
          <Route
            path="/evaluation"
            element={
              <Suspense
                fallback={
                  <div className="p-6 text-sm" style={{ color: "var(--text-muted)" }}>
                    Loading evaluation dashboard...
                  </div>
                }
              >
                <EvaluationPage />
              </Suspense>
            }
          />
          <Route path="/settings" element={<SettingsPage />} />
        </Route>
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export function App() {
  const initTheme = useThemeStore((s) => s.init);
  const hydrateAuth = useAuthStore((s) => s.hydrate);

  useEffect(() => {
    initTheme();
    void hydrateAuth();
  }, [initTheme, hydrateAuth]);

  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppRoutes />
        <ToastViewport />
      </BrowserRouter>
    </QueryClientProvider>
  );
}
