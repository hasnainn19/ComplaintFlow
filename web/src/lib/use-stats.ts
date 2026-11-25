"use client";

import { useEffect, useState } from "react";

import { api, type Stats } from "./api";

const REFRESH_MS = 10_000;

/** The pipeline totals from GET /stats, refreshed every few seconds while the page is open. */
export function useStats(initial: Stats): Stats {
  const [stats, setStats] = useState(initial);

  useEffect(() => {
    const timer = setInterval(async () => {
      try {
        const { data } = await api.GET("/stats");
        if (data) {
          setStats(data);
        }
      } catch {
        // While the API is unreachable the last totals stay on screen
      }
    }, REFRESH_MS);

    return () => clearInterval(timer);
  }, []);

  return stats;
}
