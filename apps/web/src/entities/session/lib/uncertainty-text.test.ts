import { describe, expect, test } from "vitest";

import {
  shownAlone,
  shownWithUncertainty,
  type Uncertainty,
} from "./uncertainty-text";

const error = (size: number): Uncertainty => ({ kind: "error", error: size });

const range = (
  low: number,
  high: number,
  lowOpen = false,
  highOpen = false,
): Uncertainty => ({
  kind: "range",
  low,
  high,
  lowOpen,
  highOpen,
  source: "seebeck",
});

describe("shownWithUncertainty", () => {
  test.each([
    // One digit of an error, two where the first is 1, and the value to match.
    [0.16628, 0.0262, "0,17", "±\u00a00,03"],
    [0.16628, 0.0121, "0,166", "±\u00a00,012"],
    [0.9983, 0.0057, "0,998", "±\u00a00,006"],
    [0.5, 0.098, "0,50", "±\u00a00,10"],
    // Tens and up are rounded too, and grouped from five digits.
    [5623.4, 399.1, "5600", "±\u00a0400"],
    [98765.4, 1369, "98\u00a0800", "±\u00a01400"],
    [0, 0.02, "0,00", "±\u00a00,02"],
    // A value keeps a digit under an error above it.
    [4, 30, "4", "±\u00a030"],
    [-0.147, 8, "−0,1", "±\u00a08"],
    [31200, 5e5, "30\u00a0000", "±\u00a0500\u00a0000"],
    [9999.96, 0.06, "10\u00a0000,0", "±\u00a00,1"],
    [12345.678, 0.3, "12\u00a0346", "±\u00a0<1"],
    // An error far below the value adds no digits; none is called zero.
    [1.234567, 0.0000001, "1,2346", "±\u00a0<0,0001"],
    [2, 0, "2,0000", "±\u00a00"],
  ])("%s with an error of %s", (value, size, shown, uncertainty) => {
    expect(shownWithUncertainty(value, error(size))).toEqual({
      value: shown,
      uncertainty: [uncertainty],
    });
  });

  test("gives one ± for a range as wide either way, and both sides otherwise", () => {
    expect(shownWithUncertainty(0.3, range(0.25, 0.352))).toEqual({
      value: "0,30",
      uncertainty: ["±\u00a00,05"],
    });
    expect(shownWithUncertainty(1.8, range(1.52, 2.23))).toEqual({
      value: "1,8",
      uncertainty: ["+\u00a00,4", "−\u00a00,3"],
    });
    // A value on an end of its range.
    expect(shownWithUncertainty(1.8, range(1.8, 2.23))).toEqual({
      value: "1,8",
      uncertainty: ["+\u00a00,4", "−\u00a00"],
    });
  });

  test("says which end was not found, and never as a size", () => {
    expect(
      shownWithUncertainty(1.8, range(0.8, 9.1, true, true)).uncertainty,
    ).toEqual(["0,80 to 9,1 or wider"]);
    expect(
      shownWithUncertainty(1.8, range(1.52, 9, false, true)).uncertainty,
    ).toEqual(["from 1,5 up"]);
    expect(
      shownWithUncertainty(1.8, range(0.1, 2.2, true, false)).uncertainty,
    ).toEqual(["up to 2,2"]);
  });

  test("keeps the digits of an end near 0, and does not let a range seem to reach it", () => {
    expect(shownWithUncertainty(3, range(0.4, 20, false, true))).toEqual({
      value: "3",
      uncertainty: ["from 0,40 up"],
    });
    expect(
      shownWithUncertainty(3, range(0.02, 20, true, true)).uncertainty,
    ).toEqual(["0,020 to 20 or wider"]);
    expect(shownWithUncertainty(3, range(0.02, 20)).uncertainty).toEqual([
      "0,020 to 20",
    ]);
    expect(shownWithUncertainty(-3, range(-20, -0.02)).uncertainty).toEqual([
      "−20 to −0,020",
    ]);
  });

  test("takes the digits from the larger side where the other is far smaller", () => {
    expect(shownWithUncertainty(1.8, range(1.7999, 2.23))).toEqual({
      value: "1,8",
      uncertainty: ["+\u00a00,4", "−\u00a0<0,1"],
    });
  });

  test("gives the range itself where the value is outside it", () => {
    expect(shownWithUncertainty(3, range(1.5, 2.2)).uncertainty).toEqual([
      "1,5 to 2,2",
    ]);
  });
});

test("shownAlone keeps the digits asked for", () => {
  expect(shownAlone(-1.234567, 4)).toBe("−1,235");
  expect(shownAlone(123456, 2)).toBe("120\u00a0000");
});
