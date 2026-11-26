"use client";

import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, Tooltip, XAxis, YAxis } from "recharts";

import type { ThresholdRow } from "@/lib/api";
import { formatPercent } from "@/lib/format";

const SERIES = [
  { key: "kept_product_accuracy", name: "Product accuracy", color: "var(--chart-1)" },
  { key: "kept_issue_accuracy", name: "Issue accuracy", color: "var(--chart-2)" },
] as const;

const AXIS = {
  tick: { fill: "var(--chart-label)", fontSize: 12 },
  axisLine: { stroke: "var(--chart-axis)" },
  tickLine: false,
} as const;

type Props = {
  rows: ThresholdRow[];
  currentThreshold: number;
};

export function ThresholdChart({ rows, currentThreshold }: Props) {
  // At the highest thresholds nothing may be left to score
  const points = rows.filter((row) => row.kept_product_accuracy !== null && row.kept_issue_accuracy !== null);
  const current = points.find((row) => Math.abs(row.threshold - currentThreshold) < 1e-9);

  return (
    <LineChart
      data={points}
      responsive
      width="100%"
      height={340}
      margin={{ top: 28, right: 16, bottom: 24, left: 0 }}
    >
      <CartesianGrid stroke="var(--chart-grid)" vertical={false} />

      <XAxis
        {...AXIS}
        dataKey="review_rate"
        type="number"
        domain={[0, 1]}
        ticks={[0, 0.2, 0.4, 0.6, 0.8, 1]}
        tickFormatter={(value: number) => formatPercent(value)}
        label={{
          value: "Share of complaints sent to review",
          position: "insideBottom",
          offset: -16,
          fill: "var(--chart-label)",
          fontSize: 12,
        }}
      />
      <YAxis
        {...AXIS}
        domain={[0.5, 1]}
        ticks={[0.5, 0.6, 0.7, 0.8, 0.9, 1]}
        tickFormatter={(value: number) => formatPercent(value)}
        width={48}
      />

      {current && (
        <ReferenceLine
          x={current.review_rate}
          stroke="var(--chart-label)"
          label={{
            value: `Threshold ${current.threshold.toFixed(2)}`,
            // Inside the plot, beside the line, so it never collides with the axis labels
            position: "insideTopLeft",
            fill: "var(--foreground)",
            fontSize: 12,
          }}
        />
      )}

      {SERIES.map((series) => (
        <Line
          key={series.key}
          dataKey={series.key}
          name={series.name}
          type="linear"
          stroke={series.color}
          strokeWidth={2}
          dot={{ r: 4, fill: series.color, stroke: "var(--background)", strokeWidth: 2 }}
          activeDot={{ r: 6, fill: series.color, stroke: "var(--background)", strokeWidth: 2 }}
          isAnimationActive={false}
        />
      ))}

      <Tooltip
        cursor={{ stroke: "var(--chart-axis)" }}
        content={({ active, payload }) =>
          active && payload?.length ? <ThresholdTooltip row={payload[0].payload as ThresholdRow} /> : null
        }
      />
      <Legend
        verticalAlign="top"
        align="left"
        iconType="plainline"
        // Keeps the legend in the same order as the lines, instead of alphabetical
        itemSorter={(item) => SERIES.findIndex((series) => series.key === item.dataKey)}
        wrapperStyle={{ top: 0, fontSize: 13 }}
        formatter={(value: string) => <span className="text-foreground">{value}</span>}
      />
    </LineChart>
  );
}

function ThresholdTooltip({ row }: { row: ThresholdRow }) {
  return (
    <div className="rounded-md border border-foreground/10 bg-background px-3 py-2 text-xs shadow-sm">
      <p className="font-medium">Threshold {row.threshold.toFixed(2)}</p>
      <p className="text-foreground/60">{formatPercent(row.review_rate)} sent to review</p>

      <dl className="mt-1.5 space-y-0.5">
        {SERIES.map((series) => (
          <div key={series.key} className="flex items-center gap-2">
            <span aria-hidden className="h-0.5 w-3 rounded-full" style={{ background: series.color }} />
            <dt>{series.name}</dt>
            <dd className="ml-auto pl-3 tabular-nums">{formatPercent(row[series.key])}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
