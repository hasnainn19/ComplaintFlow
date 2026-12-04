import { describe, expect, test } from "vitest";

import { rowShares, shortProduct } from "./confusion";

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
