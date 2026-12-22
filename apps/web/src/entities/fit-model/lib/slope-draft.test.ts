import { expect, test } from "vitest";

import { shownSlope, typedSlope } from "./slope-draft";

test("a typed slope in 10⁻⁴ eV/K is stored in eV/K, and shown as typed", () => {
  expect(typedSlope("1.8")).toBe(1.8e-4);
  expect(typedSlope("-2,17")).toBeCloseTo(-2.17e-4, 18);
  expect(shownSlope(1.8e-4)).toBe("1,8");
  expect(Object.is(typedSlope("-0"), 0)).toBe(true);
});

test("text, and a slope past what the server takes, are refused", () => {
  expect(typedSlope("20")).toBe(2e-3);
  expect(typedSlope("20.1")).toBeNull();
  expect(typedSlope("-21")).toBeNull();
  expect(typedSlope("")).toBeNull();
  expect(typedSlope("fast")).toBeNull();
});
