import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";
import { useToastStore } from "../stores/toastStore";

export function ToastViewport() {
  const { toasts, dismiss } = useToastStore();

  if (toasts.length === 0) return null;

  return (
    <div
      aria-live="polite"
      className="pointer-events-none fixed right-4 bottom-4 z-[60] flex w-full max-w-sm flex-col gap-2"
    >
      {toasts.map((toast) => {
        const style =
          toast.tone === "success"
            ? { color: "var(--status-ok)", bg: "var(--status-ok-soft)", Icon: CheckCircle2 }
            : toast.tone === "error"
              ? { color: "var(--status-err)", bg: "var(--status-err-soft)", Icon: AlertCircle }
              : { color: "var(--accent-text)", bg: "var(--accent-soft)", Icon: Info };

        return (
          <div
            key={toast.id}
            role={toast.tone === "error" ? "alert" : "status"}
            className="pointer-events-auto flex items-start gap-2.5 rounded-xl border px-3.5 py-3 shadow-lg backdrop-blur"
            style={{
              backgroundColor: "var(--bg-surface)",
              borderColor: style.color,
            }}
          >
            <span
              className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full"
              style={{ backgroundColor: style.bg, color: style.color }}
            >
              <style.Icon className="h-3.5 w-3.5" aria-hidden="true" />
            </span>
            <p className="flex-1 text-sm" style={{ color: "var(--text-primary)" }}>
              {toast.message}
            </p>
            <button
              type="button"
              onClick={() => dismiss(toast.id)}
              aria-label="Dismiss notification"
              className="rounded p-0.5"
              style={{ color: "var(--text-muted)" }}
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
