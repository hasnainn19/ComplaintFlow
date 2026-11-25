"use client";

import { useActionState } from "react";

import { type LoginOutcome, signIn } from "@/lib/review";
import { saveSession } from "@/lib/use-session";

const MESSAGES: Partial<Record<LoginOutcome["kind"], string>> = {
  "wrong-password": "That password is not right.",
  "not-set-up": "Reviewing is switched off on this server.",
  unavailable: "Signing in is currently unavailable. Try again in a moment.",
};

async function attempt(_previous: LoginOutcome | null, form: FormData): Promise<LoginOutcome> {
  const outcome = await signIn(String(form.get("password") ?? ""));
  if (outcome.kind === "signed-in") {
    saveSession(outcome.session);
  }

  return outcome;
}

export function SignInForm() {
  const [outcome, action, pending] = useActionState(attempt, null);

  const message =
    outcome?.kind === "limited"
      ? `Too many attempts. Try again in ${Math.ceil(outcome.retryAfterSeconds / 60)} minutes.`
      : outcome && MESSAGES[outcome.kind];

  return (
    <form action={action} className="flex flex-wrap items-end gap-3 rounded-xl bg-foreground/[0.03] p-4">
      <div>
        <label htmlFor="password" className="text-sm font-medium">
          Reviewer password
        </label>
        <input
          id="password"
          name="password"
          type="password"
          required
          autoComplete="current-password"
          aria-describedby={message ? "sign-in-message" : undefined}
          className="mt-1 block rounded-lg border border-foreground/20 bg-background p-2 text-sm"
        />
      </div>
      <button
        type="submit"
        disabled={pending}
        className="rounded-md bg-foreground px-4 py-2 text-sm font-medium text-background disabled:opacity-50"
      >
        {pending ? "Signing in…" : "Sign in to review"}
      </button>
      {message && (
        <p id="sign-in-message" role="alert" className="w-full text-sm">
          {message}
        </p>
      )}
    </form>
  );
}
