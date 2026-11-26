import type { Step } from "@/lib/live";

/** A complaint's steps as dots joined by a line, filled in as each one happens. */
export function StepTrack({ steps }: { steps: Step[] }) {
  return (
    <ol className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-foreground/60">
      {steps.map((step, index) => (
        <li key={step.label} className="flex items-center gap-2">
          {index > 0 && <span aria-hidden className="h-px w-4 bg-foreground/20" />}
          <span
            aria-hidden
            className={`size-2 rounded-full ${step.done ? "bg-foreground/70" : "border border-foreground/40"}`}
          />
          <span className={step.done ? "text-foreground/80" : undefined}>
            {step.label}
            <span className="sr-only">{step.done ? ", done" : ", not yet"}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}
