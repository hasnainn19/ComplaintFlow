import type { Stats } from "@/lib/api";
import { formatCount } from "@/lib/format";

/** The pipeline diagram's totals as a plain list, for screens too narrow for the diagram. */
export function TotalsList({ stats }: { stats: Stats }) {
  const totals = [
    { label: "Complaints", value: stats.complaints },
    { label: "Classified", value: stats.classified },
    { label: "Waiting for review", value: stats.needs_review },
    { label: "Summarised", value: stats.enriched },
  ];

  return (
    <dl className="grid grid-cols-2 gap-2 text-sm">
      {totals.map(({ label, value }) => (
        <div key={label} className="rounded-lg bg-foreground/[0.03] p-3">
          <dt className="text-xs text-foreground/60">{label}</dt>
          <dd className="text-lg font-semibold tabular-nums">{formatCount(value)}</dd>
        </div>
      ))}
    </dl>
  );
}
