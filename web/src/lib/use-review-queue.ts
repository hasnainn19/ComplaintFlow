"use client";

import { useEffect, useState } from "react";

import { api, API_BASE_URL, type ReviewItem } from "./api";
import { QUEUE_LIMIT } from "./review";

/** The review queue, reloaded whenever a complaint joins it or leaves it. */
export function useReviewQueue(initial: ReviewItem[]) {
  const [items, setItems] = useState(initial);

  useEffect(() => {
    const reload = async () => {
      try {
        const { data } = await api.GET("/review/queue", { params: { query: { limit: QUEUE_LIMIT } } });
        if (data) {
          setItems(data);
        }
      } catch {
        // The queue already shown stays until the next event
      }
    };

    const source = new EventSource(`${API_BASE_URL}/stream`);
    source.onopen = reload;
    source.addEventListener("review", reload);
    source.addEventListener("reviewed", reload);

    return () => source.close();
  }, []);

  /** Takes a decided complaint off the page straight away, before the event confirms it. */
  const remove = (complaintId: string) =>
    setItems((current) => current.filter((item) => item.complaint_id !== complaintId));

  return { items, remove };
}
