import { api } from "./api";

/** How many complaints the Review page shows at a time, oldest first. */
export const PAGE_SIZE = 10;

/** The page number in the address, read safely: anything missing or invalid is page 1. */
export function pageFrom(value: string | string[] | undefined): number {
  const page = Number(Array.isArray(value) ? value[0] : value);

  return Number.isInteger(page) && page > 0 ? page : 1;
}

export type Session = { token: string; expiresAt: string };

export type LoginOutcome =
  | { kind: "signed-in"; session: Session }
  | { kind: "wrong-password" }
  | { kind: "limited"; retryAfterSeconds: number }
  | { kind: "not-set-up" }
  | { kind: "unavailable" };

export type DecisionOutcome =
  | { kind: "saved"; action: "confirmed" | "corrected" }
  // Someone else decided it first, or it no longer exists
  | { kind: "gone" }
  | { kind: "signed-out" }
  | { kind: "unavailable" };

export function readLoginReply(status: number, body: unknown, retryAfter: string | null): LoginOutcome {
  if (status === 200 && body && typeof body === "object" && "token" in body && "expires_at" in body) {
    return { kind: "signed-in", session: { token: String(body.token), expiresAt: String(body.expires_at) } };
  }

  if (status === 401) {
    return { kind: "wrong-password" };
  }

  if (status === 429) {
    return { kind: "limited", retryAfterSeconds: Number(retryAfter) || 900 };
  }

  // The API also answers 503 when it is down, so only its own message means sign-in is switched off
  const detail = body && typeof body === "object" && "detail" in body ? String(body.detail) : "";
  if (status === 503 && detail.includes("not set up")) {
    return { kind: "not-set-up" };
  }

  return { kind: "unavailable" };
}

export function readDecisionReply(status: number, body: unknown): DecisionOutcome {
  if (status === 200 && body && typeof body === "object" && "action" in body) {
    return { kind: "saved", action: body.action === "corrected" ? "corrected" : "confirmed" };
  }

  if (status === 404 || status === 409) {
    return { kind: "gone" };
  }

  if (status === 401) {
    return { kind: "signed-out" };
  }

  return { kind: "unavailable" };
}

/** Swaps the demo password for a reviewer token, straight from the browser. */
export async function signIn(password: string): Promise<LoginOutcome> {
  try {
    const { data, error, response } = await api.POST("/auth/demo-login", { body: { password } });

    return readLoginReply(response.status, data ?? error, response.headers.get("Retry-After"));
  } catch {
    return { kind: "unavailable" };
  }
}

/** Confirms the classifier's answer, or corrects it to another product and issue. */
export async function decide(
  session: Session,
  complaintId: string,
  product: string,
  issue: string,
): Promise<DecisionOutcome> {
  try {
    const { data, error, response } = await api.POST("/review/{complaint_id}", {
      params: { path: { complaint_id: complaintId } },
      body: { product, issue },
      headers: { Authorization: `Bearer ${session.token}` },
    });

    return readDecisionReply(response.status, data ?? error);
  } catch {
    return { kind: "unavailable" };
  }
}
