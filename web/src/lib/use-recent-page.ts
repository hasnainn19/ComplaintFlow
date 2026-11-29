"use client";

import { useEffect, useRef, useState } from "react";

import { api, type RecentPage } from "./api";
import type { RecentFilter } from "./live";
import { useLiveStream } from "./live-stream";

export const RECENT_PAGE_SIZE = 10;

// Past this, the list stops offering older pages, though the database keeps more
export const MAX_RECENT_PAGES = 99;

// Events can arrive several at once; one reload shortly after covers them all
const AFTER_EVENT_MS = 500;

/** A loaded page, with the page number and filter it was loaded for. */
export type LoadedPage = RecentPage & { page: number; show: RecentFilter };

/**
 * One page of the most recently active complaints for a filter, leaving out `exclude`,
 * reloaded as complaints move on.
 */
export function useRecentPage(
  initial: LoadedPage,
  page: number,
  show: RecentFilter,
  exclude: string | undefined,
): LoadedPage {
  const [recent, setRecent] = useState(initial);
  const [reloads, setReloads] = useState(0);
  const pending = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    let current = true;

    api
      .GET("/complaints/recent", {
        params: { query: { limit: RECENT_PAGE_SIZE, offset: (page - 1) * RECENT_PAGE_SIZE, show, exclude } },
      })
      .then(({ data }) => current && data && setRecent({ ...data, page, show }))
      // The page already shown stays until the next reload
      .catch(() => {});

    // A reply for an earlier page or filter must not overwrite a newer one
    return () => {
      current = false;
    };
  }, [page, show, exclude, reloads]);

  useEffect(() => () => clearTimeout(pending.current ?? undefined), []);

  const reloadSoon = () => {
    if (pending.current) {
      return;
    }

    pending.current = setTimeout(() => {
      pending.current = null;
      setReloads((count) => count + 1);
    }, AFTER_EVENT_MS);
  };

  useLiveStream({ onOpen: reloadSoon, onEvent: reloadSoon });

  return recent;
}
