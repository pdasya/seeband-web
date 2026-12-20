import { describe, expect, it } from "vitest";

import type { Schema } from "@shared/api";

import {
  blend,
  blendCalc,
  blendValues,
  calcNear,
  GLIDE_TIME_MS,
  glideFraction,
  valuesNear,
} from "./glide";

const calc = (
  temperatureK: number[],
  curves: Schema<"CalcResponse">["curves"],
): Schema<"CalcResponse"> => ({
  temperature_k: temperatureK,
  curves,
  known_issues: [],
  rmse: {},
});

describe("glide", () => {
  it("covers the way exponentially, and a long frame no more than 100 ms would", () => {
    expect(glideFraction(33)).toBeCloseTo(
      1 - Math.exp(-33 / GLIDE_TIME_MS),
      12,
    );
    expect(glideFraction(5000)).toBe(glideFraction(100));
    expect(glideFraction(-1)).toBe(0);
  });

  it("blends positive values on a log scale and others linearly", () => {
    expect(blend(1e-6, 1e4, 0.5)).toBeCloseTo(0.1, 12);
    expect(blend(-2, 2, 0.25)).toBe(-1);
    expect(blend(-3, -1, 0.5)).toBe(-2);
    expect(blend(5, 7, 1)).toBe(7);
    expect(blend(Number.NaN, 7, 0.5)).toBe(7);
  });

  it("gives a new parameter its target and reports when values are reached", () => {
    const shown = blendValues({ a: 1 }, { a: 100, b: -3 }, 0.5);
    expect(shown.a).toBeCloseTo(10, 12);
    expect(shown.b).toBe(-3);
    expect(valuesNear(shown, { a: 100, b: -3 })).toBe(false);
    expect(valuesNear({ a: 100.000001, b: -3 }, { a: 100, b: -3 })).toBe(true);
  });

  it("blends curves on one grid only, keeping everything else of the target", () => {
    const from = calc([300, 400], { seebeck: [1e-4, null], rho: [1e-5, 2e-5] });
    const to = {
      ...calc([300, 400], { seebeck: [-1e-4, 3e-4], rho: [1e-3, 2e-5] }),
      known_issues: ["x"],
    };
    const half = blendCalc(from, to, 0.5);
    expect(half?.known_issues).toEqual(["x"]);
    expect(half?.curves.seebeck).toEqual([0, 3e-4]);
    expect(half?.curves.rho?.[0]).toBeCloseTo(1e-4, 15);
    expect(half?.curves.rho?.[1]).toBe(2e-5);
    expect(calcNear(half, to)).toBe(false);
    expect(calcNear(blendCalc(from, to, 1), to)).toBe(true);
    expect(blendCalc(calc([300], { seebeck: [1] }), to, 0.5)).toBeNull();
    expect(blendCalc(null, to, 0.5)).toBeNull();
  });

  it("blends a curve that crosses zero on one linear scale, without kinks", () => {
    const from = calc([1, 2, 3, 4, 5], { seebeck: [-2, -0.5, 0.5, 2, 5] });
    const to = calc([1, 2, 3, 4, 5], { seebeck: [10, 20, 30, 40, 50] });
    const shown = blendCalc(from, to, 0.26)?.curves.seebeck ?? [];
    for (let i = 1; i < shown.length; i += 1) {
      expect(shown[i] ?? 0).toBeGreaterThan(shown[i - 1] ?? 0);
    }
  });

  it("takes a curve of another length as it is", () => {
    const from = calc([300, 400], { seebeck: [1] });
    const to = calc([300, 400], { seebeck: [2, 3] });
    expect(blendCalc(from, to, 0.5)?.curves.seebeck).toEqual([2, 3]);
  });
});
