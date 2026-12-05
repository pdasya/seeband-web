// @vitest-environment node
import { describe, expect, test } from "vitest";

import { lastDrop, logRows, trendLines } from "@/model/iterationTrace";
import type { FitModeDescription } from "@/model/selection";
import type { IterationPoint } from "@/session/store";

const point = (
  iteration: number,
  chi2: number,
  stage: IterationPoint["stage"],
  parameters: Record<string, number>,
): IterationPoint => ({
  iteration,
  chi2,
  stage,
  elapsedS: iteration / 10,
  parameters,
});

const TRACE: IterationPoint[] = [
  point(1, 1000, "quick", { fermi_energy: 100, A: 1 }),
  point(3, 100, "quick", { fermi_energy: 200, A: 1 }),
  point(12, 300, "all", { fermi_energy: 200, A: 1.5 }),
  point(14, 250, "all", { fermi_energy: 210, A: 1.5 }),
  point(20, 240, "final", { fermi_energy: 210, A: 1.6 }),
];

const MODE = {
  parameters: [
    {
      name: "fermi_energy",
      display_scale: 1,
      fit_scale: 1,
      display_factor: 1 / 11604.518,
    },
    { name: "A", display_scale: 1, fit_scale: 1, display_factor: 1 },
  ],
} as unknown as FitModeDescription;

describe("the iteration trace", () => {
  test("the last drop is within a stage, and none where a stage begins", () => {
    expect(lastDrop(TRACE.slice(0, 2))).toBe(900);
    expect(lastDrop(TRACE.slice(0, 3))).toBeNull();
    expect(lastDrop(TRACE)).toBeNull();
    expect(lastDrop([])).toBeNull();
  });

  test("the line splits the quick pass from the rest and ends at the last point", () => {
    const lines = trendLines(TRACE, 56, 18);
    expect(lines?.quick.split(" ")).toHaveLength(2);
    expect(lines?.rest.split(" ")).toHaveLength(3);
    expect(lines?.last.x).toBeCloseTo(54);
    expect(trendLines([], 56, 18)).toBeNull();
  });

  test("log rows are newest first, with Δχ² only within a stage and the largest relative move", () => {
    const rows = logRows(TRACE, MODE);
    expect(rows.map((r) => r.iteration)).toEqual([20, 14, 12, 3, 1]);
    expect(rows.map((r) => r.delta)).toEqual([null, -50, null, -900, null]);
    expect(rows.map((r) => r.begins)).toEqual([
      "final",
      null,
      "all",
      null,
      null,
    ]);
    // A 1 → 1.5 is 50 %, E_F did not move; E_F 100 → 200 K is shown in eV.
    expect(rows[2]?.moved?.change).toBeCloseTo(0.5);
    expect(rows[3]?.moved?.change).toBeCloseTo(100 / 11604.518);
    expect(rows[4]?.moved).toBeNull();
  });
});
