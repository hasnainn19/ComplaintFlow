"use client";

import { useEffect, useRef, useState } from "react";

import { api, type Stats } from "./api";

const REFRESH_MS = 10_000;

// Events can arrive several at once; one reload shortly after covers them all
const AFTER_EVENT_MS = 500;

/** The latest totals, or null while the API is unreachable. */
async function fetchStats(): Promise<Stats | null> {
  try {
    const { data } = await api.GET("/stats");
    return data ?? null;
  } catch {
    return null;
  }
}

/**
 * The pipeline totals from GET /stats, refreshed every few seconds while the page is open.
 * Call `refreshSoon` when something happens, so the totals keep up with what is on screen.
 * While the API is unreachable, the last totals stay on screen.
 */
export function useStats(initial: Stats) {
  const [stats, setStats] = useState(initial);
  const pending = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    const timer = setInterval(async () => {
      const latest = await fetchStats();
      if (latest) {
        setStats(latest);
      }
    }, REFRESH_MS);

    return () => clearInterval(timer);
  }, []);

  const refreshSoon = () => {
    if (pending.current) {
      return;
    }

    pending.current = setTimeout(async () => {
      pending.current = null;

      const latest = await fetchStats();
      if (latest) {
        setStats(latest);
      }
    }, AFTER_EVENT_MS);
  };

  return { stats, refreshSoon };
}
