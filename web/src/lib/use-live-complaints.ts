"use client";

import { useEffect, useReducer, useState } from "react";

import { api, API_BASE_URL, type RecentComplaint } from "./api";
import { initialLiveState, LIVE_EVENT_NAMES, type LiveEvent, liveReducer } from "./live";

export type Connection = "connecting" | "live" | "reconnecting" | "offline";

/** The newest complaints, kept up to date from GET /stream, and the state of that connection. */
export function useLiveComplaints(initial: RecentComplaint[]) {
  const [state, dispatch] = useReducer(liveReducer, initial, initialLiveState);
  const [connection, setConnection] = useState<Connection>("connecting");

  useEffect(() => {
    const source = new EventSource(`${API_BASE_URL}/stream`);

    // Events sent while the page was disconnected are missed, so every connection reloads the list
    source.onopen = async () => {
      setConnection("live");

      const { data } = await api.GET("/complaints/recent");
      if (data) {
        dispatch({ type: "loaded", complaints: data });
      }
    };

    // The browser reconnects by itself unless the API refused the stream outright
    source.onerror = () => {
      setConnection(source.readyState === EventSource.CLOSED ? "offline" : "reconnecting");
    };

    for (const name of LIVE_EVENT_NAMES) {
      source.addEventListener(name, (message) => {
        const event = { name, data: JSON.parse(message.data) } as LiveEvent;
        dispatch({ type: "event", event });
      });
    }

    return () => source.close();
  }, []);

  return { complaints: state.complaints, connection };
}
