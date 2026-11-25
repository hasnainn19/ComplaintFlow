"use client";

import { useState } from "react";

import { api, type ReviewQueue } from "./api";
import { useLiveStream } from "./live-stream";
import { PAGE_SIZE } from "./review";

/** One page of the review queue, reloaded whenever a complaint joins the queue or leaves it. */
export function useReviewQueue(initial: ReviewQueue, offset: number) {
  const [queue, setQueue] = useState(initial);

  const reload = async () => {
    try {
      const { data } = await api.GET("/review/queue", {
        params: { query: { limit: PAGE_SIZE, offset } },
      });
      if (data) {
        setQueue(data);
      }
    } catch {
      // The page already shown stays until the next event
    }
  };

  const connection = useLiveStream({
    onOpen: reload,
    onEvent: (event) => {
      if (event.name === "review" || event.name === "reviewed") {
        reload();
      }
    },
  });

  /** Takes a decided complaint off the page straight away, before the event confirms it. */
  const remove = (complaintId: string) =>
    setQueue((current) => ({
      items: current.items.filter((item) => item.complaint_id !== complaintId),
      total: Math.max(0, current.total - 1),
    }));

  return { ...queue, connection, remove };
}
