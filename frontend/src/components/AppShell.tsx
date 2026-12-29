import { useQuery } from "@tanstack/react-query";
import {
  BarChart3,
  BookOpen,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquareText,
  SearchCode,
  Settings,
  X,
} from "lucide-react";
import { useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import { BrandLogo } from "./BrandLogo";
import { ThemeToggle } from "./ThemeToggle";

const NAV_ITEMS = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/knowledge-base", label: "Knowledge Base", icon: BookOpen },
  { to: "/assistant", label: "AI Assistant", icon: MessageSquareText },
  { to: "/playground", label: "Retrieval Playground", icon: SearchCode },
  { to: "/evaluation", label: "Evaluation", icon: BarChart3 },
  { to: "/settings", label: "Settings", icon: Settings },
];

const ROUTE_TITLES: Record<string, string> = {
  "/": "Dashboard",
  "/assistant": "AI Assistant",
  "/knowledge-base": "Knowledge Base",
  "/playground": "Retrieval Playground",
  "/evaluation": "Evaluation",
  "/settings": "Settings",
};

export function AppShell() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const { user, logout } = useAuthStore();
  const navigate = useNavigate();
  const location = useLocation();

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: api.getHealth,
    refetchInterval: 30_000,
    retry: 1,
  });

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  const pageTitle =
    ROUTE_TITLES[location.pathname] ??
    (location.pathname.startsWith("/knowledge-base/") ? "Knowledge Base" : "Workspace");

  const statusMeta = healthQuery.isLoading
    ? { label: "Checking API", color: "var(--text-muted)", bg: "var(--bg-elevated)" }
    : healthQuery.isError
      ? { label: "API Offline", color: "var(--status-err)", bg: "var(--status-err-soft)" }
      : healthQuery.data?.status === "ok"
        ? { label: "API & DB Online", color: "var(--status-ok)", bg: "var(--status-ok-soft)" }
        : { label: "API Live · DB Offline", color: "var(--status-warn)", bg: "var(--status-warn-soft)" };

  const sidebarContent = (
    <div className="flex h-full flex-col">
      <div
        className="flex h-16 items-center justify-between border-b px-4"
        style={{ borderColor: "var(--border-subtle)" }}
      >
        <BrandLogo />
        <button
          type="button"
          onClick={() => setMobileOpen(false)}
          aria-label="Close navigation menu"
          className="rounded-md p-1.5 lg:hidden"
          style={{ color: "var(--text-secondary)" }}
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="flex-1 space-y-1 p-3" aria-label="Main navigation">
        {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            onClick={() => setMobileOpen(false)}
            className="group flex items-center justify-between rounded-lg px-3 py-2 text-sm font-medium transition-colors"
            style={({ isActive }) => ({
              backgroundColor: isActive ? "var(--accent-soft)" : "transparent",
              color: isActive ? "var(--accent-text)" : "var(--text-secondary)",
            })}
          >
            <span className="flex items-center gap-2.5">
              <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{label}</span>
            </span>
          </NavLink>
        ))}
      </nav>

      <div
        className="border-t p-3"
        style={{ borderColor: "var(--border-subtle)" }}
      >
        <div
          className="mb-2 rounded-lg px-3 py-2"
          style={{ backgroundColor: "var(--bg-elevated)" }}
        >
          <div className="truncate text-xs font-medium" style={{ color: "var(--text-primary)" }}>
            {user?.full_name}
          </div>
          <div className="truncate text-[11px]" style={{ color: "var(--text-muted)" }}>
            {user?.email}
          </div>
        </div>
        <button
          type="button"
          onClick={handleLogout}
          className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition-colors hover:opacity-90"
          style={{ color: "var(--text-secondary)" }}
        >
          <LogOut className="h-4 w-4" aria-hidden="true" />
          Sign out
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen" style={{ backgroundColor: "var(--bg-app)" }}>
      {/* Desktop sidebar */}
      <aside
        className="hidden w-64 shrink-0 border-r lg:block"
        style={{
          backgroundColor: "var(--bg-sidebar)",
          borderColor: "var(--border-subtle)",
        }}
      >
        <div className="sticky top-0 h-screen">{sidebarContent}</div>
      </aside>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <button
            type="button"
            aria-label="Close overlay"
            className="fixed inset-0 bg-black/60"
            onClick={() => setMobileOpen(false)}
          />
          <aside
            className="relative z-10 h-full w-64 border-r"
            style={{
              backgroundColor: "var(--bg-sidebar)",
              borderColor: "var(--border-subtle)",
            }}
          >
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header
          className="sticky top-0 z-30 flex h-16 items-center justify-between border-b px-4 backdrop-blur md:px-6"
          style={{
            backgroundColor: "color-mix(in srgb, var(--bg-app) 85%, transparent)",
            borderColor: "var(--border-subtle)",
          }}
        >
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="rounded-lg border p-2 lg:hidden"
              style={{
                borderColor: "var(--border-subtle)",
                color: "var(--text-secondary)",
              }}
            >
              <Menu className="h-4 w-4" />
            </button>
            <h1 className="text-base font-semibold tracking-tight" style={{ color: "var(--text-primary)" }}>
              {pageTitle}
            </h1>
          </div>

          <div className="flex items-center gap-2.5">
            <span
              className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium"
              style={{ backgroundColor: statusMeta.bg, color: statusMeta.color }}
            >
              <span
                className="h-1.5 w-1.5 rounded-full"
                style={{ backgroundColor: statusMeta.color }}
              />
              {statusMeta.label}
            </span>
            <ThemeToggle />
          </div>
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 p-4 md:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
