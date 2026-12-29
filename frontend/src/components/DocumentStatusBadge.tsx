import { AlertCircle, CheckCircle2, Clock, Loader2 } from "lucide-react";
import type { DocumentStatus } from "../types/api";

const STATUS_META: Record<
  DocumentStatus,
  { label: string; color: string; bg: string; spin?: boolean }
> = {
  pending: {
    label: "Pending",
    color: "var(--text-secondary)",
    bg: "var(--bg-elevated)",
  },
  processing: {
    label: "Processing",
    color: "var(--status-warn)",
    bg: "var(--status-warn-soft)",
    spin: true,
  },
  indexed: {
    label: "Indexed",
    color: "var(--status-ok)",
    bg: "var(--status-ok-soft)",
  },
  failed: {
    label: "Failed",
    color: "var(--status-err)",
    bg: "var(--status-err-soft)",
  },
};

interface DocumentStatusBadgeProps {
  status: DocumentStatus;
}

export function DocumentStatusBadge({ status }: DocumentStatusBadgeProps) {
  const meta = STATUS_META[status];
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium"
      style={{ backgroundColor: meta.bg, color: meta.color }}
    >
      {status === "pending" && <Clock className="h-3 w-3" aria-hidden="true" />}
      {status === "processing" && (
        <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
      )}
      {status === "indexed" && <CheckCircle2 className="h-3 w-3" aria-hidden="true" />}
      {status === "failed" && <AlertCircle className="h-3 w-3" aria-hidden="true" />}
      {meta.label}
    </span>
  );
}
