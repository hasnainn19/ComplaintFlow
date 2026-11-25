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

/** The listeners of the shared stream, and whether it is currently connected. */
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

      // A listener joining an open stream loads its data now, as it would have on connecting
      if (open) {
        listener.open();
      }

      return () => {
        listeners.delete(listener);
      };
    },
  };
}

/** Holds one connection to GET /stream for the whole site, shared by every page. */
export function LiveStreamProvider({ children }: { children: ReactNode }) {
  const [listeners] = useState(createListeners);
  const [connection, setConnection] = useState<Connection>("connecting");

  useEffect(() => {
    const source = new EventSource(`${API_BASE_URL}/stream`);

    source.onopen = () => {
      listeners.setOpen(true);
      setConnection("live");
      listeners.notifyOpen();
    };

    source.onerror = () => {
      listeners.setOpen(false);
      setConnection(connectionAfterError(source));
    };

    for (const name of LIVE_EVENT_NAMES) {
      source.addEventListener(name, (message) => {
        listeners.notifyEvent({ name, data: JSON.parse(message.data) } as LiveEvent);
      });
    }

    return () => {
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
 * The shared stream's connection. `onEvent` hears every event; `onOpen` runs each time the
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
