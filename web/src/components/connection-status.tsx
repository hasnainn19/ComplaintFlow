"use client";

import type { Connection } from "@/lib/connection";
import { useLiveStream } from "@/lib/live-stream";

const STYLES: Record<Connection, { label: string; dot: string; ping: boolean }> = {
  connecting: { label: "Connecting", dot: "bg-amber-500", ping: true },
  live: { label: "Live", dot: "bg-green-600", ping: false },
  reconnecting: { label: "Reconnecting", dot: "bg-amber-500", ping: true },
  offline: { label: "Offline", dot: "bg-red-600", ping: false },
};

/** A dot and a word for the site's connection to the live stream. */
export function ConnectionStatus() {
  const connection = useLiveStream();
  const { label, dot, ping } = STYLES[connection];

  return (
    <p role="status" className="flex items-center gap-2 text-xs font-medium text-foreground/80">
      <span aria-hidden className="relative flex size-2.5">
        {/* A ring that grows and fades from the dot while the site is trying to connect */}
        {ping && <span className={`absolute size-full rounded-full opacity-75 motion-safe:animate-ping ${dot}`} />}
        <span className={`relative size-2.5 rounded-full ${dot}`} />
      </span>
      {label}
    </p>
  );
}
