/** A grey placeholder shown while a section loads. */
export function Skeleton({ className }: { className: string }) {
  return <div aria-hidden className={`animate-pulse rounded-lg bg-foreground/5 ${className}`} />;
}
