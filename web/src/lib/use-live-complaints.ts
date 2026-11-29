"use client";

import { useReducer } from "react";

import { api, type RecentComplaint } from "./api";
import { initialLiveState, type LiveEvent, liveReducer } from "./live";
import { useLiveStream } from "./live-stream";

/**
 * The newest complaints, kept up to date from the live stream.
 * `onEvent` is also told about every event, for anything else on the page that reacts to them.
 */
export function useLiveComplaints(initial: RecentComplaint[], onEvent?: (event: LiveEvent) => void) {
  const [state, dispatch] = useReducer(liveReducer, initial, initialLiveState);

  const reload = async () => {
    try {
      const { data } = await api.GET("/complaints/recent");
      if (data) {
        dispatch({ type: "loaded", complaints: data.items });
      }
    } catch {
      // If the list cannot be reloaded, the complaints already shown stay
    }
  };

  useLiveStream({
    onOpen: reload,
    onEvent: (event) => {
      dispatch({ type: "event", event });
      onEvent?.(event);

      // A reviewed complaint may have arrived long ago and not be on the page, so the list is reloaded
      if (event.name === "reviewed") {
        reload();
      }
    },
  });

  return state.complaints;
}
