"use client";

import { useState } from "react";

import { api, type Complaint } from "./api";
import { useLiveStream } from "./live-stream";

/** One complaint, reloaded each time the live stream says it has moved on. Null until first loaded. */
export function useFollowedComplaint(complaintId: string): Complaint | null {
  const [complaint, setComplaint] = useState<Complaint | null>(null);

  const reload = async () => {
    try {
      const { data } = await api.GET("/complaints/{complaint_id}", {
        params: { path: { complaint_id: complaintId } },
      });
      if (data) {
        setComplaint(data);
      }
    } catch {
      // The next event tries again
    }
  };

  // Loading once the stream is open means no step can happen unseen in between
  useLiveStream({
    onOpen: reload,
    onEvent: (event) => {
      if (event.data.complaint_id === complaintId) {
        reload();
      }
    },
  });

  return complaint;
}
