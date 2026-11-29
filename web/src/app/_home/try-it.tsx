"use client";

import { Suspense, useActionState, useRef } from "react";

import { ComplaintDetails } from "@/components/complaint-details";
import type { Sample } from "@/lib/api";
import type { Connection } from "@/lib/connection";
import { useLiveStream } from "@/lib/live-stream";
import { type Outcome, submit, type Values } from "@/lib/submit";
import { useFollowedComplaint } from "@/lib/use-followed-complaint";

import { ExamplePicker } from "./example-picker";

const EMPTY: Values = { narrative: "", company: "", state: "" };

type TryState = {
  outcome: Outcome | null;
  /** The last complaint sent, still followed when a later attempt fails. */
  followed: string | null;
};

async function send(previous: TryState, form: FormData): Promise<TryState> {
  const values: Values = {
    narrative: String(form.get("narrative") ?? ""),
    company: String(form.get("company") ?? ""),
    state: String(form.get("state") ?? ""),
  };

  const outcome = await submit(form.get("intent") === "sample" ? "sample" : "write", values);

  return { outcome, followed: outcome.kind === "sent" ? outcome.complaintId : previous.followed };
}

export function TryIt({ examples }: { examples: Promise<Sample[]> }) {
  const [{ outcome, followed }, action, pending] = useActionState(send, { outcome: null, followed: null });
  const connection = useLiveStream();

  // The live stream doubles as a check that the pipeline is up, so nothing is sent while it is down
  const disabled = pending || connection !== "live";
  const form = useRef<HTMLFormElement>(null);

  // The fields keep no state of their own, so an example is written straight into them
  const fill = (example: Sample) => {
    const fields = form.current?.elements;
    const set = (name: string, value: string | null | undefined) => {
      const field = fields?.namedItem(name);
      if (field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement) {
        field.value = value ?? "";
      }
    };

    set("narrative", example.narrative);
    set("company", example.company);
    set("state", example.state);
  };

  // React clears a form after its action runs; refilling it keeps the visitor's text when something went wrong
  const values = outcome && outcome.kind !== "sent" ? outcome.values : EMPTY;
  const errors = outcome?.kind === "invalid" ? outcome.errors : {};

  return (
    <div className="grid gap-10 lg:grid-cols-2">
      <form ref={form} action={action} className="space-y-4">
        <Suspense fallback={null}>
          <ExamplePicker examples={examples} onPick={fill} />
        </Suspense>

        <div>
          <label htmlFor="narrative" className="text-sm font-medium">
            Your complaint
          </label>
          <textarea
            id="narrative"
            name="narrative"
            required
            minLength={20}
            maxLength={10_000}
            rows={8}
            defaultValue={values.narrative}
            placeholder="Describe what happened with a bank, lender, card or debt collector."
            aria-invalid={Boolean(errors.narrative)}
            aria-describedby={errors.narrative ? "narrative-error" : undefined}
            className="mt-1 w-full rounded-lg border border-foreground/20 aria-invalid:border-[#d03b3b] bg-background p-3 text-sm"
          />
          {errors.narrative && (
            <p id="narrative-error" className="mt-1 text-sm text-[#d03b3b]">
              {errors.narrative}
            </p>
          )}
          <p className="mt-1 text-xs text-foreground/60">
            What you send appears in the Live section for everyone, so leave out names, account numbers and anything
            else personal.
          </p>
        </div>

        <div className="grid gap-4 sm:grid-cols-[1fr_8rem]">
          <div>
            <label htmlFor="company" className="text-sm font-medium">
              Company <span className="font-normal text-foreground/60">(optional)</span>
            </label>
            <input
              id="company"
              name="company"
              maxLength={200}
              defaultValue={values.company}
              aria-invalid={Boolean(errors.company)}
              aria-describedby={errors.company ? "company-error" : undefined}
              className="mt-1 w-full rounded-lg border border-foreground/20 aria-invalid:border-[#d03b3b] bg-background p-2 text-sm"
            />
            {errors.company && (
              <p id="company-error" className="mt-1 text-sm text-[#d03b3b]">
                {errors.company}
              </p>
            )}
          </div>

          <div>
            <label htmlFor="state" className="text-sm font-medium">
              State <span className="font-normal text-foreground/60">(optional)</span>
            </label>
            <input
              id="state"
              name="state"
              maxLength={2}
              pattern="[A-Za-z]{2}"
              placeholder="DE"
              defaultValue={values.state}
              aria-invalid={Boolean(errors.state)}
              aria-describedby={errors.state ? "state-error" : undefined}
              className="mt-1 w-full rounded-lg border border-foreground/20 aria-invalid:border-[#d03b3b] bg-background p-2 text-sm uppercase"
            />
            {errors.state && (
              <p id="state-error" className="mt-1 text-sm text-[#d03b3b]">
                {errors.state}
              </p>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <button
            type="submit"
            name="intent"
            value="write"
            disabled={disabled}
            className="rounded-md bg-foreground px-4 py-2 text-sm font-medium text-background disabled:opacity-50"
          >
            Send my complaint
          </button>
          {/* A sample needs nothing typed, so the browser's checks on the fields are skipped */}
          <button
            type="submit"
            name="intent"
            value="sample"
            formNoValidate
            disabled={disabled}
            className="rounded-md border border-foreground/20 px-4 py-2 text-sm hover:bg-foreground/5 disabled:opacity-50"
          >
            Send a real sample instead
          </button>
          {pending && <span className="text-sm text-foreground/60">Sending…</span>}
        </div>

        <Notice outcome={outcome} connection={connection} />
      </form>

      <div aria-live="polite">
        {followed ? (
          <Followed key={followed} complaintId={followed} />
        ) : (
          <p className="rounded-xl bg-foreground/[0.03] p-6 text-sm text-foreground/60">
            Once you send a complaint, it appears here and updates as it is classified and summarised, usually
            within a few seconds.
          </p>
        )}
      </div>
    </div>
  );
}

const NOTICE = "rounded-md border-l-2 border-amber-500 bg-amber-500/10 px-3 py-2 text-sm text-foreground/80";

function Notice({ outcome, connection }: { outcome: Outcome | null; connection: Connection }) {
  if (connection === "reconnecting" || connection === "offline") {
    return (
      <p role="status" className={NOTICE}>
        The pipeline is currently unavailable, so complaints cannot be sent.
      </p>
    );
  }

  if (outcome?.kind === "limited") {
    const minutes = Math.ceil(outcome.retryAfterSeconds / 60);

    return (
      <p role="alert" className={NOTICE}>
        You have sent 10 complaints in the last hour, the most the demo allows. Try again in {minutes}{" "}
        {minutes === 1 ? "minute" : "minutes"}.
      </p>
    );
  }

  if (outcome?.kind === "unavailable") {
    return (
      <p role="alert" className={NOTICE}>
        The pipeline is currently unavailable. Try again in a moment.
      </p>
    );
  }

  return null;
}

function Followed({ complaintId }: { complaintId: string }) {
  const complaint = useFollowedComplaint(complaintId);

  return (
    <div className="rounded-xl border border-foreground/10 p-5 text-sm">
      {complaint ? <ComplaintDetails complaint={complaint} /> : <p className="text-foreground/60">Queued…</p>}
    </div>
  );
}
