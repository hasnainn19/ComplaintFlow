"use client";

import { catchError, type ErrorInfo } from "next/error";
import { useTransition } from "react";

function UnavailableFallback({ message }: { message: string }, { retry }: ErrorInfo) {
  const [pending, startTransition] = useTransition();

  // Server error messages are hidden in production builds, so the fallback says what failed instead
  return (
    <div role="alert" className="rounded-lg border border-foreground/10 p-6">
      <p className="font-medium">{message}</p>
      <p className="mt-1 text-sm text-foreground/60">The API may be restarting. Try again in a moment.</p>
      <button
        type="button"
        disabled={pending}
        onClick={() => startTransition(() => retry())}
        className="mt-4 rounded-md border border-foreground/20 px-3 py-1.5 text-sm hover:bg-foreground/5 disabled:opacity-50"
      >
        {pending ? "Trying…" : "Try again"}
      </button>
    </div>
  );
}

/** Shows a short message with a retry button in place of its children if they fail to load. */
export const Unavailable = catchError(UnavailableFallback);
