import { type Urgency, URGENCY_STYLES } from "@/lib/labels";

/** A complaint's urgency as a coloured dot beside its label. */
export function UrgencyLabel({ urgency, className = "" }: { urgency: Urgency; className?: string }) {
  const { label, dot } = URGENCY_STYLES[urgency];

  return (
    <span className={`flex items-center gap-1.5 ${className}`}>
      <span aria-hidden className={`size-2 rounded-full ${dot}`} />
      {label}
    </span>
  );
}
