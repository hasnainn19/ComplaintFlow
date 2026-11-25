import { describe, expect, test } from "vitest";

import { pageFrom, readDecisionReply, readLoginReply } from "./review";

describe("readLoginReply", () => {
  test("the right password gives a session", () => {
    const body = { token: "abc", expires_at: "2026-11-25T08:00:00Z" };

    expect(readLoginReply(200, body, null)).toEqual({
      kind: "signed-in",
      session: { token: "abc", expiresAt: "2026-11-25T08:00:00Z" },
    });
  });

  test("each refusal says why", () => {
    expect(readLoginReply(401, { detail: "Wrong password" }, null).kind).toBe("wrong-password");
    expect(readLoginReply(429, {}, "600")).toEqual({ kind: "limited", retryAfterSeconds: 600 });
    expect(readLoginReply(503, { detail: "Review sign-in is not set up on this server" }, null).kind).toBe(
      "not-set-up",
    );
    expect(readLoginReply(500, null, null).kind).toBe("unavailable");
  });
});

describe("readDecisionReply", () => {
  test("a saved decision says whether it confirmed or corrected", () => {
    expect(readDecisionReply(200, { complaint_id: "1", action: "corrected", result: {} })).toEqual({
      kind: "saved",
      action: "corrected",
    });
  });

  test("a complaint already decided or missing is gone", () => {
    expect(readDecisionReply(409, {}).kind).toBe("gone");
    expect(readDecisionReply(404, {}).kind).toBe("gone");
  });

  test("an expired token signs the reviewer out", () => {
    expect(readDecisionReply(401, {}).kind).toBe("signed-out");
  });
});

describe("pageFrom", () => {
  test("reads the page number from the address", () => {
    expect(pageFrom("3")).toBe(3);
    expect(pageFrom(["2", "5"])).toBe(2);
  });

  test("anything missing or invalid is the first page", () => {
    for (const value of [undefined, "", "0", "-1", "2.5", "abc"]) {
      expect(pageFrom(value)).toBe(1);
    }
  });
});
