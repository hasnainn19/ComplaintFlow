import { formatTime } from "@/lib/format";

/** When a complaint arrived, in the visitor's own time zone. */
export function ReceivedTime({ at }: { at: string }) {
  return (
    // The server renders its own time zone; the browser corrects it, so the mismatch is expected
    <time dateTime={at} suppressHydrationWarning>
      {formatTime(at)}
    </time>
  );
}
