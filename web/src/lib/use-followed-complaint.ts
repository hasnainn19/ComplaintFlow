"use client";

import { useEffect, useState } from "react";

import { api, API_BASE_URL, type Complaint } from "./api";
import { LIVE_EVENT_NAMES } from "./live";

/** One complaint, reloaded each time the event stream says it has moved on. Null until first loaded. */
export function useFollowedComplaint(complaintId: string): Complaint | null {
  const [complaint, setComplaint] = useState<Complaint | null>(null);

  useEffect(() => {
    let current = true;

    const reload = async () => {
      try {
        const { data } = await api.GET("/complaints/{complaint_id}", {
          params: { path: { complaint_id: complaintId } },
        });
        if (current && data) {
          setComplaint(data);
        }
      } catch {
        // The next event tries again
      }
    };

    const source = new EventSource(`${API_BASE_URL}/stream`);

    // Loading once the stream is open means no step can happen unseen in between
    source.onopen = reload;

    for (const name of LIVE_EVENT_NAMES) {
      source.addEventListener(name, (message) => {
        if (JSON.parse(message.data).complaint_id === complaintId) {
          reload();
        }
      });
    }

    return () => {
      current = false;
      source.close();
    };
  }, [complaintId]);

  return complaint;
}
