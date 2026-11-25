import { api } from "./api";

export type Field = "narrative" | "company" | "state";

export type Values = Record<Field, string>;

export type Outcome =
  | { kind: "sent"; complaintId: string }
  | { kind: "invalid"; errors: Partial<Record<Field, string>>; values: Values }
  | { kind: "limited"; retryAfterSeconds: number; values: Values }
  | { kind: "unavailable"; values: Values };

const FIELD_MESSAGES: Record<Field, string> = {
  narrative: "Write between 20 and 10,000 characters.",
  company: "Keep the company name under 200 characters.",
  state: "Use a two-letter state code, such as DE.",
};

type ValidationDetail = { loc: (string | number)[] };

/** What a submission's reply means for the visitor: the new complaint's ID, or what went wrong. */
export function readReply(
  status: number,
  body: unknown,
  retryAfter: string | null,
  values: Values,
): Outcome {
  if (status === 202 && body && typeof body === "object" && "complaint_id" in body) {
    return { kind: "sent", complaintId: String(body.complaint_id) };
  }

  if (status === 422) {
    // FastAPI names each invalid field in loc, after "body"
    const details = (body as { detail?: ValidationDetail[] } | null)?.detail ?? [];
    const errors: Partial<Record<Field, string>> = {};
    for (const { loc } of details) {
      const field = loc.at(-1);
      if (field === "narrative" || field === "company" || field === "state") {
        errors[field] = FIELD_MESSAGES[field];
      }
    }

    return { kind: "invalid", errors, values };
  }

  if (status === 429) {
    return { kind: "limited", retryAfterSeconds: Number(retryAfter) || 3600, values };
  }

  return { kind: "unavailable", values };
}

/** Sends the visitor's own complaint, or a real sample one, straight from the browser. */
export async function submit(intent: "write" | "sample", values: Values): Promise<Outcome> {
  try {
    const { data, error, response } =
      intent === "sample"
        ? await api.POST("/complaints/samples")
        : await api.POST("/complaints", {
            body: {
              narrative: values.narrative,
              company: values.company || null,
              // The API expects capitals; people often type state codes in lower case
              state: values.state.toUpperCase() || null,
            },
          });

    return readReply(response.status, data ?? error, response.headers.get("Retry-After"), values);
  } catch {
    return { kind: "unavailable", values };
  }
}
