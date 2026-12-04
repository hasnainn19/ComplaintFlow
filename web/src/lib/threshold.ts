import type { ThresholdRow } from "./api";

/** The sweep's row for this threshold, if it has one. */
export function rowAt(rows: ThresholdRow[], threshold: number): ThresholdRow | undefined {
  return rows.find((row) => Math.abs(row.threshold - threshold) < 1e-9);
}

/** A share sent to review as "1 complaint in N", e.g. 0.069 -> 14; null when nothing goes to review. */
export function oneIn(reviewRate: number): number | null {
  return reviewRate > 0 ? Math.round(1 / reviewRate) : null;
}
