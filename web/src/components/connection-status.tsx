import type { Connection } from "@/lib/connection";

const STYLES: Record<Connection, { label: string; dot: string }> = {
  connecting: { label: "Connecting", dot: "bg-foreground/30" },
  live: { label: "Live", dot: "bg-[#0ca30c] animate-pulse" },
  reconnecting: { label: "Reconnecting", dot: "bg-[#fab219]" },
  offline: { label: "Offline", dot: "bg-[#d03b3b]" },
};

/** A coloured dot and a word for the page's live connection; `detail` says what it means here. */
export function ConnectionStatus({ connection, detail }: { connection: Connection; detail?: string }) {
  return (
    <p role="status" className="flex items-center gap-2 text-sm text-foreground/70">
      <span aria-hidden className={`size-2 rounded-full ${STYLES[connection].dot}`} />
      {STYLES[connection].label}
      {detail && <span className="text-foreground/60">· {detail}</span>}
    </p>
  );
}
