import { describe, expect, test } from "vitest";

import type { ThresholdRow } from "./api";
import { oneIn, rowAt } from "./threshold";

function row(threshold: number, reviewRate: number): ThresholdRow {
  return {
    threshold,
    review_rate: reviewRate,
    kept_product_accuracy: 0.9,
    kept_issue_accuracy: 0.6,
    kept_issue_macro_f1: 0.5,
    reviewed_issue_accuracy: 0.2,
  };
}

describe("rowAt", () => {
  test("finds the row for a threshold despite rounding", () => {
    const rows = [row(0.25, 0.038), row(0.3, 0.069)];

    expect(rowAt(rows, 0.1 + 0.2)?.review_rate).toBe(0.069);
  });

  test("gives nothing for a threshold the sweep did not include", () => {
    expect(rowAt([row(0.3, 0.069)], 0.33)).toBeUndefined();
  });
});

describe("oneIn", () => {
  test("turns a review rate into 1 complaint in N", () => {
    expect(oneIn(0.069)).toBe(14);
    expect(oneIn(0.5)).toBe(2);
  });

  test("gives null when nothing goes to review", () => {
    expect(oneIn(0)).toBeNull();
  });
});
