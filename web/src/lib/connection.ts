/** The state of a page's event stream, as shown beside its content. */
export type Connection = "connecting" | "live" | "reconnecting" | "offline";

/** What a stream error means: the browser reconnects by itself unless the API refused the stream outright. */
export function connectionAfterError(source: EventSource): Connection {
  return source.readyState === EventSource.CLOSED ? "offline" : "reconnecting";
}
