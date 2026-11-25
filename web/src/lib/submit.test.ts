import { describe, expect, test } from "vitest";

import { readReply, type Values } from "./submit";

const VALUES: Values = { narrative: "too short", company: "", state: "Delaware" };

describe("readReply", () => {
  test("an accepted complaint gives its ID", () => {
    expect(readReply(202, { complaint_id: "api-1", status: "queued" }, null, VALUES)).toEqual({
      kind: "sent",
      complaintId: "api-1",
    });
  });

  test("invalid fields each get a message, and the visitor's text is kept", () => {
    const body = {
      detail: [
        { loc: ["body", "narrative"], msg: "String should have at least 20 characters", type: "string_too_short" },
        { loc: ["body", "state"], msg: "String should match pattern", type: "string_pattern_mismatch" },
      ],
    };

    const outcome = readReply(422, body, null, VALUES);

    expect(outcome.kind).toBe("invalid");
    if (outcome.kind === "invalid") {
      expect(Object.keys(outcome.errors).sort()).toEqual(["narrative", "state"]);
      expect(outcome.values).toBe(VALUES);
    }
  });

  test("the hourly limit says how long to wait", () => {
    expect(readReply(429, { detail: "Too many" }, "1380", VALUES)).toMatchObject({
      kind: "limited",
      retryAfterSeconds: 1380,
    });
  });

  test("anything else means the API is unavailable", () => {
    expect(readReply(503, { detail: "Database unavailable" }, null, VALUES).kind).toBe("unavailable");
  });
});
