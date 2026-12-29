import { Sparkles } from "lucide-react";

interface BrandLogoProps {
  compact?: boolean;
}

export function BrandLogo({ compact = false }: BrandLogoProps) {
  return (
    <div className="flex items-center gap-2.5">
      <div
        className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg"
        style={{
          background: "linear-gradient(135deg, #6366f1 0%, #4338ca 100%)",
          color: "#ffffff",
        }}
      >
        <Sparkles className="h-4 w-4" aria-hidden="true" />
      </div>
      {!compact && (
        <div className="leading-tight">
          <div className="text-sm font-semibold tracking-tight" style={{ color: "var(--text-primary)" }}>
            RAG Intelligence
          </div>
          <div className="text-[11px]" style={{ color: "var(--text-muted)" }}>
            Knowledge Workbench
          </div>
        </div>
      )}
    </div>
  );
}
