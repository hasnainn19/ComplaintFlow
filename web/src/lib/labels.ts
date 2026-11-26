/** How each way a complaint can come in is named on the site. */
export const SOURCE_LABELS: Record<string, string> = {
  api: "Visitor",
  sample: "Sample",
  feed: "Demo feed",
  replay: "Replay",
};

// Urgency wears a status colour, always beside its label so colour never carries it alone
export const URGENCY_STYLES = {
  high: { label: "High urgency", dot: "bg-[#d03b3b]" },
  medium: { label: "Medium urgency", dot: "bg-[#fab219]" },
  low: { label: "Low urgency", dot: "bg-[#0ca30c]" },
} as const;

export type Urgency = keyof typeof URGENCY_STYLES;
