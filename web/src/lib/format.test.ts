import { describe, expect, test } from "vitest";

import { formatDecimal, formatDuration, formatPercent, formatUsd } from "./format";

describe("formatPercent", () => {
  test("keeps at most one decimal place", () => {
    expect(formatPercent(0.8491)).toBe("84.9%");
    expect(formatPercent(0.5)).toBe("50%");
  });

  test("shows a dash for a missing value", () => {
    expect(formatPercent(null)).toBe("–");
  });
});

describe("formatDecimal", () => {
  test("always shows three decimal places", () => {
    expect(formatDecimal(0.45)).toBe("0.450");
    expect(formatDecimal(0.47418)).toBe("0.474");
  });
});

describe("formatUsd", () => {
  test("keeps an extra digit for amounts under ten cents", () => {
    expect(formatUsd(0.036)).toBe("$0.036");
  });

  test("uses cents otherwise", () => {
    expect(formatUsd(0)).toBe("$0.00");
    expect(formatUsd(0.24)).toBe("$0.24");
  });
});

describe("formatDuration", () => {
  test("picks milliseconds, seconds or minutes by size", () => {
    expect(formatDuration(220.4)).toBe("220 ms");
    expect(formatDuration(2100)).toBe("2.1 s");
    expect(formatDuration(293_700)).toBe("4.9 min");
  });

  test("shows a dash for a missing value", () => {
    expect(formatDuration(null)).toBe("–");
  });
});
