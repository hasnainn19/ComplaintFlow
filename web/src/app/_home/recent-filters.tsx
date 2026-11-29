import type { RecentFilter } from "@/lib/live";

const FILTERS: { value: RecentFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "waiting", label: "Waiting for review" },
  { value: "high", label: "High urgency" },
];

type Props = {
  filter: RecentFilter;
  onChange: (filter: RecentFilter) => void;
};

export function RecentFilters({ filter, onChange }: Props) {
  return (
    <div role="group" aria-label="Show" className="flex flex-wrap gap-1 text-sm">
      {FILTERS.map(({ value, label }) => (
        <button
          key={value}
          type="button"
          aria-pressed={filter === value}
          onClick={() => onChange(value)}
          className={`rounded-md px-3 py-1.5 transition-colors ${
            filter === value
              ? "bg-foreground text-background"
              : "text-foreground/70 hover:bg-foreground/5 hover:text-foreground"
          }`}
        >
          {label}
        </button>
      ))}
    </div>
  );
}
