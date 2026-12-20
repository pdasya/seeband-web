// @vitest-environment node
import { describe, expect, test } from "vitest";

import { MODELS } from "@e2e/support/models";
import type { ModelDescription } from "@shared/api";

import { assumptionsKey, fitAssumptions } from "./fit-assumptions";
import { fitModeOf } from "./selection";
import type { Selection } from "./selection-state";

const models = MODELS.models as ModelDescription[];

const modeOf = (model: string, fitMode: string) => {
  const mode = fitModeOf(
    models.find(({ id }) => id === model),
    fitMode,
  );

  if (mode === undefined) {
    throw new Error(`no ${fitMode}`);
  }

  return mode;
};

const SELECTION = {
  model: "dpb",
  fitMode: "dpb_s_rho",
  scattering: "acPh",
  band1Degeneracy: 1,
  band2Degeneracy: 1,
} as Selection;

const keyOf = (
  selection: Partial<Selection> = {},
  customBounds: Record<
    string,
    Record<string, { lower: number; upper: number }>
  > = {},
) => {
  const chosen = { ...SELECTION, ...selection };
  const mode = modeOf(chosen.model ?? "dpb", chosen.fitMode ?? "dpb_s_rho");

  return assumptionsKey(
    mode,
    chosen.scattering,
    fitAssumptions({ selection: chosen, customBounds }, mode),
  );
};

describe("fitAssumptions", () => {
  test("shows every bound a DPB fit rests on, the description's as starting assumptions, and N1 and N2", () => {
    const assumptions = fitAssumptions(
      { selection: SELECTION, customBounds: {} },
      modeOf("dpb", "dpb_s_rho"),
    );

    expect(
      assumptions.bounds.map(({ parameter }) => parameter.name).sort(),
    ).toEqual(["A", "B", "band_gap", "fermi_energy", "m_eff"].sort());
    expect(assumptions.bounds.every(({ custom }) => !custom)).toBe(true);
    expect(assumptions.degeneracy).toEqual({ band1: 1, band2: 1 });
  });

  test("marks the user's own bounds", () => {
    const assumptions = fitAssumptions(
      {
        selection: SELECTION,
        customBounds: { dpb_s_rho: { band_gap: { lower: 0, upper: 2000 } } },
      },
      modeOf("dpb", "dpb_s_rho"),
    );
    const gap = assumptions.bounds.find(
      ({ parameter }) => parameter.name === "band_gap",
    );

    expect(gap).toMatchObject({
      bounds: { lower: 0, upper: 2000 },
      custom: true,
    });
  });

  test("has no valley multiplicities for a mode without them", () => {
    const assumptions = fitAssumptions(
      {
        selection: { ...SELECTION, model: "spb", fitMode: "spb_s" },
        customBounds: {},
      },
      modeOf("spb", "spb_s"),
    );

    expect(assumptions.degeneracy).toBeNull();
    expect(assumptions.bounds.map(({ parameter }) => parameter.name)).toEqual([
      "fermi_energy",
    ]);
  });
});

describe("assumptionsKey", () => {
  test("changes with a bound, N1, N2, the scattering or the mode", () => {
    const base = keyOf();
    for (const other of [
      keyOf({}, { dpb_s_rho: { band_gap: { lower: 0, upper: 2000 } } }),
      keyOf({ band1Degeneracy: 2 }),
      keyOf({ band2Degeneracy: 4 }),
      keyOf({ scattering: "dis" }),
      keyOf({ fitMode: "dpb_s_rho_rh" }),
    ]) {
      expect(other).not.toBe(base);
    }
  });

  test("does not follow bounds of another mode, or the start values", () => {
    expect(keyOf({}, { dpb_s: { band_gap: { lower: 0, upper: 2000 } } })).toBe(
      keyOf(),
    );
    // Start values are not part of what it takes, so no edit of them can change it.
    expect(keyOf({ minTemperatureK: 10, maxTemperatureK: 20 })).toBe(keyOf());
  });

  test("ignores N1 and N2 in a mode without them", () => {
    const spb = { model: "spb", fitMode: "spb_s", scattering: null };
    expect(keyOf({ ...spb, band1Degeneracy: 3 })).toBe(keyOf(spb));
  });
});
