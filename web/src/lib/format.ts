const percent = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 1 });
const count = new Intl.NumberFormat("en-US");
const decimal = new Intl.NumberFormat("en-US", { minimumFractionDigits: 3, maximumFractionDigits: 3 });

// In the visitor's own locale and time zone, which the server cannot know
const time = new Intl.DateTimeFormat(undefined, { timeStyle: "medium" });

export function formatPercent(value: number | null): string {
  return value === null ? "–" : percent.format(value);
}

export function formatCount(value: number): string {
  return count.format(value);
}

export function formatDecimal(value: number): string {
  return decimal.format(value);
}

export function formatUsd(value: number): string {
  // Costs here are often fractions of a cent, so small amounts keep more digits
  const digits = value > 0 && value < 0.1 ? 3 : 2;

  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(value);
}

export function formatTime(iso: string): string {
  return time.format(new Date(iso));
}

export function formatDuration(ms: number | null): string {
  if (ms === null) {
    return "–";
  }

  if (ms < 1000) {
    return `${Math.round(ms)} ms`;
  }

  return ms < 60_000 ? `${(ms / 1000).toFixed(1)} s` : `${(ms / 60_000).toFixed(1)} min`;
}
