"use client";

import type { Connection } from "@/lib/connection";
import { useLiveStream } from "@/lib/live-stream";

const STYLES: Record<Connection, { label: string; dot: string }> = {
  connecting: { label: "Connecting", dot: "bg-[#fab219] motion-safe:animate-pulse" },
  live: { label: "Live", dot: "bg-[#0ca30c]" },
  reconnecting: { label: "Reconnecting", dot: "bg-[#fab219] motion-safe:animate-pulse" },
  offline: { label: "Offline", dot: "border border-foreground/50" },
};

/** A dot and a word for the site's connection to the live stream. */
export function ConnectionStatus() {
  const connection = useLiveStream();

  return (
    <p role="status" className="flex items-center gap-1.5 text-xs text-foreground/60">
      <span aria-hidden className={`size-2 rounded-full ${STYLES[connection].dot}`} />
      {STYLES[connection].label}
    </p>
  );
}
