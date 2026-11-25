"use client";

import { createContext, type ReactNode, use, useEffect, useEffectEvent, useState } from "react";

import { API_BASE_URL } from "./api";
import { type Connection, connectionAfterError } from "./connection";
import { LIVE_EVENT_NAMES, type LiveEvent } from "./live";

type Listener = {
  event: (event: LiveEvent) => void;
  open: () => void;
};

type LiveStream = {
  connection: Connection;
  subscribe: (listener: Listener) => () => void;
};

const LiveStreamContext = createContext<LiveStream | null>(null);

// How long to wait before connecting again once the browser has given up, doubling up to the maximum
const FIRST_RETRY_MS = 5_000;
const MAX_RETRY_MS = 60_000;

/** The wait before retry number `attempt`, counting from 0. */
function retryDelay(attempt: number): number {
  const delay = Math.min(FIRST_RETRY_MS * 2 ** attempt, MAX_RETRY_MS);

  // Varied a little so that many open pages do not all retry at once
  return delay * (0.8 + Math.random() * 0.4);
}

/** The stream's listeners, and whether the stream is currently connected. */
function createListeners() {
  const listeners = new Set<Listener>();
  let open = false;

  return {
    setOpen(value: boolean) {
      open = value;
    },

    notifyOpen() {
      for (const listener of listeners) {
        listener.open();
      }
    },

    notifyEvent(event: LiveEvent) {
      for (const listener of listeners) {
        listener.event(event);
      }
    },

    subscribe(listener: Listener) {
      listeners.add(listener);

      // A listener added while the stream is open is told straight away, so it loads its data
      if (open) {
        listener.open();
      }

      return () => {
        listeners.delete(listener);
      };
    },
  };
}

/** Keeps a connection to GET /stream open and passes its events to every listener. */
export function LiveStreamProvider({ children }: { children: ReactNode }) {
  const [listeners] = useState(createListeners);
  const [connection, setConnection] = useState<Connection>("connecting");

  useEffect(() => {
    let source: EventSource;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let attempt = 0;

    const connect = () => {
      source = new EventSource(`${API_BASE_URL}/stream`);

      source.onopen = () => {
        attempt = 0;
        listeners.setOpen(true);
        setConnection("live");
        listeners.notifyOpen();
      };

      source.onerror = () => {
        listeners.setOpen(false);
        setConnection(connectionAfterError(source));

        // The browser retries dropped connections itself but gives up on an error reply, such as a 503
        if (source.readyState === EventSource.CLOSED) {
          retry = setTimeout(connect, retryDelay(attempt));
          attempt += 1;
        }
      };

      for (const name of LIVE_EVENT_NAMES) {
        source.addEventListener(name, (message) => {
          listeners.notifyEvent({ name, data: JSON.parse(message.data) } as LiveEvent);
        });
      }
    };

    connect();

    return () => {
      clearTimeout(retry);
      listeners.setOpen(false);
      source.close();
    };
  }, [listeners]);

  return (
    <LiveStreamContext value={{ connection, subscribe: listeners.subscribe }}>{children}</LiveStreamContext>
  );
}

type Handlers = {
  onEvent?: (event: LiveEvent) => void;
  // Events sent while disconnected are missed, so this is where a page loads or reloads its data
  onOpen?: () => void;
};

/**
 * The stream's connection state. `onEvent` hears every event; `onOpen` runs each time the
 * stream connects, and straight away if it already is.
 */
export function useLiveStream({ onEvent, onOpen }: Handlers = {}): Connection {
  const stream = use(LiveStreamContext);
  if (!stream) {
    throw new Error("useLiveStream must be used inside a LiveStreamProvider");
  }

  // Always the latest handlers, without subscribing again when they change
  const handleEvent = useEffectEvent((event: LiveEvent) => onEvent?.(event));
  const handleOpen = useEffectEvent(() => onOpen?.());

  const { subscribe } = stream;
  useEffect(
    () =>
      subscribe({
        event: (event) => handleEvent(event),
        open: () => handleOpen(),
      }),
    [subscribe],
  );

  return stream.connection;
}
