import type { Stats } from "@/lib/api";
import { formatCount, formatDuration, formatUsd } from "@/lib/format";

type Tile = {
  label: string;
  value: string;
  detail?: string;
};

function tiles(stats: Stats): Tile[] {
  return [
    { label: "Complaints received", value: formatCount(stats.complaints) },
    { label: "Classified", value: formatCount(stats.classified) },
    { label: "Waiting for review", value: formatCount(stats.needs_review) },
    { label: "Reviewed by a person", value: formatCount(stats.reviewed) },
    {
      label: "Summarised",
      value: formatCount(stats.enriched),
      detail: "Repeated text reuses its earlier summary",
    },
    {
      label: "LLM calls today",
      value: `${formatCount(stats.llm_calls_today)} / ${formatCount(stats.llm_daily_cap)}`,
      detail: `${formatUsd(stats.llm_cost_today_usd)} today, ${formatUsd(stats.llm_cost_total_usd)} in total`,
    },
    {
      label: "Median time to classify",
      value: formatDuration(stats.median_classification_ms),
      detail: "Last 24 hours, from arrival to saved answer",
    },
    {
      label: "Median time to summarise",
      value: formatDuration(stats.median_enrichment_ms),
      detail: "Last 24 hours, including reused summaries",
    },
  ];
}

export function PipelineTotals({ stats }: { stats: Stats }) {
  return (
    <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-foreground/10 bg-foreground/10 sm:grid-cols-4">
      {tiles(stats).map((tile) => (
        <div key={tile.label} className="bg-background p-4">
          <dt className="text-sm text-foreground/60">{tile.label}</dt>
          <dd className="mt-1 text-2xl font-semibold tabular-nums">{tile.value}</dd>
          {tile.detail && <dd className="mt-1 text-xs text-foreground/60">{tile.detail}</dd>}
        </div>
      ))}
    </dl>
  );
}
