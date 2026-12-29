import { LockKeyhole } from "lucide-react";

interface ModulePlaceholderPageProps {
  phase: string;
  title: string;
  description: string;
  plannedItems: string[];
}

export function ModulePlaceholderPage({
  phase,
  title,
  description,
  plannedItems,
}: ModulePlaceholderPageProps) {
  return (
    <div className="surface-card rounded-2xl p-6 md:p-8">
      <div className="flex flex-wrap items-center gap-2.5">
        <span
          className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 font-mono text-xs"
          style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent-text)" }}
        >
          <LockKeyhole className="h-3 w-3" aria-hidden="true" />
          Scheduled for {phase}
        </span>
      </div>
      <h2 className="mt-4 text-xl font-semibold tracking-tight" style={{ color: "var(--text-primary)" }}>
        {title}
      </h2>
      <p className="mt-2 max-w-2xl text-sm leading-relaxed" style={{ color: "var(--text-secondary)" }}>
        {description}
      </p>
      <ul className="mt-5 grid gap-2 sm:grid-cols-2">
        {plannedItems.map((item) => (
          <li
            key={item}
            className="rounded-lg border px-3.5 py-2.5 text-sm"
            style={{
              backgroundColor: "var(--bg-elevated)",
              borderColor: "var(--border-subtle)",
              color: "var(--text-secondary)",
            }}
          >
            {item}
          </li>
        ))}
      </ul>
    </div>
  );
}
