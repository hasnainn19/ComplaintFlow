"use client";

import { useEffect, useEffectEvent, useReducer, useState } from "react";

import { api, API_BASE_URL, type RecentComplaint } from "./api";
import { initialLiveState, LIVE_EVENT_NAMES, type LiveEvent, liveReducer } from "./live";

export type Connection = "connecting" | "live" | "reconnecting" | "offline";

/**
 * The newest complaints, kept up to date from GET /stream, and the state of that connection.
 * `onEvent` is also told about every event, for anything else on the page that reacts to them.
 */
export function useLiveComplaints(initial: RecentComplaint[], onEvent?: (event: LiveEvent) => void) {
  const [state, dispatch] = useReducer(liveReducer, initial, initialLiveState);
  const [connection, setConnection] = useState<Connection>("connecting");

  // Always calls the latest onEvent without reopening the stream when it changes
  const handleEvent = useEffectEvent((event: LiveEvent) => {
    dispatch({ type: "event", event });
    onEvent?.(event);
  });

  useEffect(() => {
    const source = new EventSource(`${API_BASE_URL}/stream`);

    const reload = async () => {
      try {
        const { data } = await api.GET("/complaints/recent");
        if (data) {
          dispatch({ type: "loaded", complaints: data });
        }
      } catch {
        // If the list cannot be reloaded, the complaints already shown stay
      }
    };

    // Events sent while the page was disconnected are missed, so every connection reloads the list
    source.onopen = () => {
      setConnection("live");
      reload();
    };

    // The browser reconnects by itself unless the API refused the stream outright
    source.onerror = () => {
      setConnection(source.readyState === EventSource.CLOSED ? "offline" : "reconnecting");
    };

    for (const name of LIVE_EVENT_NAMES) {
      source.addEventListener(name, (message) => {
        handleEvent({ name, data: JSON.parse(message.data) } as LiveEvent);

        // A reviewed complaint may have arrived long ago and not be on the page, so the list is reloaded
        if (name === "reviewed") {
          reload();
        }
      });
    }

    return () => source.close();
  }, []);

  return { complaints: state.complaints, connection };
}
