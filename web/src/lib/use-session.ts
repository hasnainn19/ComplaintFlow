"use client";

import { useSyncExternalStore } from "react";

import type { Session } from "./review";

// Kept for the browser tab only, so closing the tab signs the reviewer out
const KEY = "complaintflow-review-session";

const listeners = new Set<() => void>();

// Used instead when the browser refuses storage (some private modes), lasting until the page closes
let inMemory: string | null = null;

function read(): string | null {
  try {
    return sessionStorage.getItem(KEY);
  } catch {
    return inMemory;
  }
}

function parse(stored: string | null): Session | null {
  if (!stored) {
    return null;
  }

  try {
    const session: Session = JSON.parse(stored);
    return Date.parse(session.expiresAt) > Date.now() ? session : null;
  } catch {
    return null;
  }
}

function subscribe(listener: () => void) {
  listeners.add(listener);

  return () => listeners.delete(listener);
}

export function saveSession(session: Session | null) {
  inMemory = session ? JSON.stringify(session) : null;

  try {
    if (inMemory) {
      sessionStorage.setItem(KEY, inMemory);
    } else {
      sessionStorage.removeItem(KEY);
    }
  } catch {
    // Storage is unavailable, so the copy in memory is what read() returns
  }

  for (const listener of listeners) {
    listener();
  }
}

/** The signed-in reviewer's session in this tab, or null. Always null while rendering on the server. */
export function useSession(): Session | null {
  // The stored text is the snapshot, since a parsed object would be new on every read
  const stored = useSyncExternalStore(subscribe, read, () => null);

  return parse(stored);
}
