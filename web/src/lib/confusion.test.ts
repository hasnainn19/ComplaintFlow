import { describe, expect, test } from "vitest";

import { mostConfusedPair, rowShares, shortProduct, weakestProduct } from "./confusion";

describe("rowShares", () => {
  test("divides each count by its row total", () => {
    expect(rowShares([[8, 2], [1, 9]])).toEqual([[0.8, 0.2], [0.1, 0.9]]);
  });

  test("leaves an empty row at zero", () => {
    expect(rowShares([[0, 0]])).toEqual([[0, 0]]);
  });
});

describe("shortProduct", () => {
  test("shortens long product names and keeps the others", () => {
    expect(shortProduct("Checking or savings account")).toBe("Checking or savings");
    expect(shortProduct("Mortgage")).toBe("Mortgage");
  });
});

const LABELS = ["Checking or savings account", "Credit card", "Prepaid card"];
const MATRIX = [
  [17, 2, 0],
  [3, 15, 1],
  [4, 0, 2],
];

describe("mostConfusedPair", () => {
  test("adds up the mistakes in both directions", () => {
    expect(mostConfusedPair(LABELS, MATRIX)).toEqual({
      first: "Checking or savings account",
      second: "Credit card",
      count: 5,
    });
  });

  test("gives null when there are no mistakes", () => {
    expect(mostConfusedPair(LABELS, [[1, 0, 0], [0, 1, 0], [0, 0, 1]])).toBeNull();
  });
});

describe("weakestProduct", () => {
  test("finds the product with the smallest share right", () => {
    expect(weakestProduct(LABELS, MATRIX)).toEqual({ product: "Prepaid card", correct: 2, total: 6 });
  });

  test("skips a product with no complaints", () => {
    expect(weakestProduct(LABELS, [[1, 0, 0], [1, 1, 0], [0, 0, 0]])?.product).toBe("Credit card");
  });
});
