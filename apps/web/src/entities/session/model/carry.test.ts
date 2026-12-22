import { describe, expect, test } from "vitest";

import type { Schema } from "@shared/api";

import { carriedNames, carryParameters } from "./carry";

interface Spec {
  value: number;
  role?: "fitted" | "fixed";
  editable?: boolean;
  maximum?: number;
}

const mode = (
  id: string,
  specs: Record<string, number | Spec>,
): Schema<"FitModeResponse"> =>
  ({
    id,
    parameters: Object.entries(specs).map(([name, spec]) => {
      const {
        value,
        role = "fitted",
        editable = true,
        maximum = 1e6,
      } = typeof spec === "number" ? { value: spec } : spec;

      return {
        name,
        role,
        bounds_editable: editable,
        core_range: { minimum: -1e6, maximum, step: 1, default: value },
      };
    }),
  }) as unknown as Schema<"FitModeResponse">;

// As SPB: the mass is fixed in S and S + ρ, the modes start from other values, only S + ρ has A,
// and the user cannot bound E_F or A.
const S = mode("spb_s", {
  band_mass: { value: 1.01, role: "fixed" },
  fermi_energy: { value: 100, editable: false },
});
const S_RHO = mode("spb_s_rho", {
  band_mass: { value: -1, role: "fixed" },
  fermi_energy: { value: -100, editable: false },
  A: { value: 4e4, editable: false },
});
// As DPB, whose E_F and A the user can bound, and whose A ends at 10⁶.
const DPB = mode("dpb_s_rho", {
  m_eff: 1.01,
  band_gap: 1000,
  fermi_energy: -100,
  A: 4e4,
});
const DPB_S = mode("dpb_s", { band_gap: 1000, fermi_energy: -100 });

const EMPTY = {
  parameters: {},
  customBounds: {},
  held: {},
  guessedParameters: {},
};

describe("carryParameters", () => {
  test("takes the shown value of each shared parameter, set or default", () => {
    const carried = carryParameters(
      { ...EMPTY, parameters: { spb_s: { fermi_energy: 250 } } },
      S,
      S_RHO,
    );

    expect(carried.parameters.spb_s_rho).toEqual({
      band_mass: 1.01,
      fermi_energy: 250,
    });
    expect(carried.parameters.spb_s).toEqual({ fermi_energy: 250 });
    // A carried default is no one's choice, so an automatic guess may replace it.
    expect(carried.guessedParameters.spb_s_rho).toEqual({ band_mass: 1.01 });
  });

  test("leaves a default unset where the new mode has the same one", () => {
    const carried = carryParameters(
      { ...EMPTY, parameters: { dpb_s_rho: { band_gap: 800, A: 5e4 } } },
      DPB_S,
      DPB,
    );

    // An automatic guess takes an unset value for a default, and fills it.
    expect(carried.parameters.dpb_s_rho).toEqual({ A: 5e4 });
  });

  test("takes bounds and holds along between modes that let the user set them", () => {
    const carried = carryParameters(
      {
        ...EMPTY,
        parameters: { dpb_s_rho: { band_gap: 800, A: 5e4 } },
        customBounds: {
          dpb_s_rho: {
            band_gap: { lower: 500, upper: 900 },
            A: { lower: 1, upper: 9e4 },
          },
        },
        held: { dpb_s_rho: ["band_gap", "A"] },
        guessedParameters: { dpb_s_rho: { band_gap: 800 } },
      },
      DPB,
      DPB_S,
    );

    expect(carried.parameters.dpb_s).toEqual({ band_gap: 800 });
    expect(carried.customBounds.dpb_s).toEqual({
      band_gap: { lower: 500, upper: 900 },
    });
    expect(carried.held.dpb_s).toEqual(["band_gap"]);
    expect(carried.guessedParameters.dpb_s).toEqual({ band_gap: 800 });
  });

  test("drops the new mode's bounds and holds of a shared parameter the old one had not", () => {
    const carried = carryParameters(
      {
        ...EMPTY,
        customBounds: { dpb_s: { band_gap: { lower: 0, upper: 1 } } },
        held: { dpb_s: ["band_gap"] },
        guessedParameters: { dpb_s: { band_gap: 1 } },
      },
      DPB,
      DPB_S,
    );

    expect(carried.customBounds.dpb_s).toEqual({});
    expect(carried.held.dpb_s).toEqual([]);
    expect(carried.guessedParameters.dpb_s).toEqual({});
  });

  test("carries no bounds where the new mode does not let the user set them", () => {
    const carried = carryParameters(
      {
        ...EMPTY,
        parameters: { dpb_s_rho: { fermi_energy: 300 } },
        customBounds: {
          dpb_s_rho: { fermi_energy: { lower: 0, upper: 500 } },
        },
        held: { dpb_s_rho: ["fermi_energy"] },
      },
      DPB,
      S_RHO,
    );

    expect(carried.parameters.spb_s_rho).toMatchObject({ fermi_energy: 300 });
    expect(carried.customBounds.spb_s_rho).toBeUndefined();
    // E_F is fitted in SPB S + ρ, so its hold follows.
    expect(carried.held.spb_s_rho).toEqual(["fermi_energy"]);
  });

  test("holds no parameter the new mode does not fit", () => {
    const S_RHO_RH = mode("spb_s_rho_rh", { band_mass: 1, fermi_energy: 100 });
    const carried = carryParameters(
      { ...EMPTY, held: { spb_s_rho_rh: ["band_mass"] } },
      S_RHO_RH,
      S,
    );

    expect(carried.held.spb_s ?? []).toEqual([]);
  });

  test("leaves behind a value outside the new mode's range", () => {
    const carried = carryParameters(
      { ...EMPTY, parameters: { spb_s_rho_rh: { A: 3e6, fermi_energy: 50 } } },
      mode("spb_s_rho_rh", {
        fermi_energy: 100,
        A: { value: 4e4, maximum: 1e7 },
      }),
      DPB,
    );

    expect(carried.parameters.dpb_s_rho).toEqual({ fermi_energy: 50 });
  });

  test("keeps every object when nothing changes, so a recorded guess still holds", () => {
    const state = {
      ...EMPTY,
      parameters: {
        dpb_s: { band_gap: 800, fermi_energy: -50 },
        dpb_s_rho: { band_gap: 800, fermi_energy: -50, A: 5e4 },
      },
      guessedParameters: {
        dpb_s: { band_gap: 800, fermi_energy: -50 },
        dpb_s_rho: { band_gap: 800, fermi_energy: -50 },
      },
    };
    const carried = carryParameters(state, DPB_S, DPB);

    expect(carried.parameters).toBe(state.parameters);
    expect(carried.customBounds).toBe(state.customBounds);
    expect(carried.held).toBe(state.held);
    expect(carried.guessedParameters).toBe(state.guessedParameters);
  });

  test("changes nothing for the same mode", () => {
    const state = { ...EMPTY, parameters: { spb_s: { fermi_energy: 1 } } };
    expect(carryParameters(state, S, S)).toBe(state);
  });
});

describe("carriedNames", () => {
  test("names what a change of model takes along", () => {
    expect(carriedNames(EMPTY, S_RHO, DPB)).toEqual(["fermi_energy", "A"]);
    expect(carriedNames(EMPTY, S, S)).toEqual([]);
  });
});

test.each(["acPh", "dis", "ionized", "acPhDis"])(
  "converted DPB preserves mode-specific transport controls while %s is selected",
  (scattering) => {
    const rho = mode("dpb_s_rho", { band_gap: 1000, A: 100, B: 1, C: 1, D: 1 });
    const hall = { ...rho, id: "dpb_s_rho_rh" };
    const state = {
      ...EMPTY,
      selection: {
        model: "dpb",
        fitMode: "dpb_s_rho",
        band1Degeneracy: 1,
        band2Degeneracy: 1,
        minTemperatureK: 100,
        maxTemperatureK: 800,
        legacySource: "archived",
        parameterization: "explicit_density_v1" as const,
        scattering,
      },
      parameters: {
        dpb_s_rho: { band_gap: 900, A: 200, B: 2, C: 3, D: 4 },
        dpb_s_rho_rh: { A: 500, B: 5, C: 6, D: 7 },
      },
      customBounds: {
        dpb_s_rho_rh: {
          A: { lower: 400, upper: 600 },
          B: { lower: 4, upper: 6 },
          C: { lower: 5, upper: 9 },
          D: { lower: 6, upper: 8 },
        },
      },
      held: { dpb_s_rho: ["A", "D"], dpb_s_rho_rh: ["B", "C"] },
    };
    const next = carryParameters(state, rho, hall);
    expect(next.parameters.dpb_s_rho_rh).toEqual({
      band_gap: 900,
      A: 500,
      B: 5,
      C: 6,
      D: 7,
    });
    expect(next.customBounds).toEqual(state.customBounds);
    expect(next.held).toEqual(state.held);
    const back = carryParameters(
      { ...next, selection: { ...state.selection, scattering: "acPhDis" } },
      hall,
      rho,
    );
    expect(back.parameters.dpb_s_rho).toEqual(state.parameters.dpb_s_rho);
    expect(back.customBounds).toEqual(state.customBounds);
    expect(back.held).toEqual(state.held);
  },
);

test("explicit ionized B carries with its override range, also from S-only", () => {
  // As explicit DPB: the base B is 0.9..1.1, ionized impurities widen it, and only that override
  // gives dpb_s a B.
  const wide = {
    name: "B",
    role: "fitted",
    bounds_editable: true,
    core_range: { minimum: 0, maximum: 100, step: 0.0001, default: 1 },
  };
  const withWideB = (description: Schema<"FitModeResponse">) =>
    ({
      ...description,
      parameter_overrides: { ionized: [wide] },
    }) as unknown as Schema<"FitModeResponse">;
  const narrowB = { value: 1, maximum: 1.1 };
  const s = withWideB(mode("dpb_s", { band_offset_k: 100 }));
  const rho = withWideB(mode("dpb_s_rho", { band_offset_k: 100, B: narrowB }));
  const hall = withWideB(
    mode("dpb_s_rho_rh", { band_offset_k: 100, B: narrowB }),
  );
  const state = {
    ...EMPTY,
    selection: {
      model: "dpb",
      fitMode: "dpb_s",
      band1Degeneracy: 1,
      band2Degeneracy: 1,
      minTemperatureK: 100,
      maxTemperatureK: 800,
      parameterization: "explicit_fermi_v1" as const,
      scattering: "ionized",
    },
    parameters: { dpb_s: { B: 5 } },
    customBounds: { dpb_s: {}, dpb_s_rho: {} },
    held: { dpb_s: ["B"] },
  };
  const toRho = carryParameters(state, s, rho);
  expect(toRho.parameters.dpb_s_rho).toEqual({ B: 5 });
  expect(toRho.held.dpb_s_rho).toEqual(["B"]);
  const withBounds = {
    ...state,
    ...toRho,
    customBounds: { dpb_s_rho: { B: { lower: 2, upper: 8 } } },
  };
  const toHall = carryParameters(withBounds, rho, hall);
  expect(toHall.parameters.dpb_s_rho_rh).toEqual({ B: 5 });
  expect(toHall.customBounds.dpb_s_rho_rh).toEqual({
    B: { lower: 2, upper: 8 },
  });
  // Without ionized impurities the base range applies, and 5 stays behind.
  const acoustic = {
    ...withBounds,
    selection: { ...state.selection, scattering: "acPh" },
  };
  expect(carryParameters(acoustic, rho, hall).parameters.dpb_s_rho_rh).toBe(
    undefined,
  );
});

describe("holds and bounds across a mode that sets the parameter", () => {
  // As explicit DPB: S-only takes B, C and D as fixed inputs, S + ρ and S + ρ + R_H fit them, and
  // only S + ρ + R_H fits m₁.
  const fixed = (value: number): Spec => ({
    value,
    role: "fixed",
    editable: false,
  });
  const sOnly = mode("dpb_s", {
    fermi_energy: -100,
    B: fixed(1),
    C: fixed(0),
    D: fixed(0),
    m1: fixed(1),
  });
  const rho = mode("dpb_s_rho", {
    fermi_energy: -100,
    A: 4e4,
    B: 1,
    C: 0,
    D: 0,
    m1: fixed(1),
  });
  const hall = mode("dpb_s_rho_rh", {
    fermi_energy: -100,
    A: 4e4,
    B: 1,
    C: 0,
    D: 0,
    m1: 1,
  });
  type State = Parameters<typeof carryParameters>[0];
  const through = (state: State, ...modes: Schema<"FitModeResponse">[]) =>
    modes.slice(1).reduce<State>((current, to, i) => {
      const from = modes[i];

      return from === undefined
        ? current
        : { ...current, ...carryParameters(current, from, to) };
    }, state);

  test("survive S + ρ → S → S + ρ", () => {
    const state = {
      ...EMPTY,
      parameters: { dpb_s_rho: { C: 1.2, D: 1.4 } },
      customBounds: { dpb_s_rho: { C: { lower: 1, upper: 2 } } },
      held: { dpb_s_rho: ["C", "D"] },
    };
    const back = through(state, rho, sOnly, rho);

    expect(back.held.dpb_s_rho).toEqual(["C", "D"]);
    expect(back.customBounds.dpb_s_rho).toEqual({
      C: { lower: 1, upper: 2 },
    });
    expect(back.held.dpb_s ?? []).toEqual([]);
    expect(back.parameters.dpb_s_rho).toMatchObject({ C: 1.2, D: 1.4 });
  });

  test("survive S + ρ + R_H → S → S + ρ + R_H, m₁ among them", () => {
    const state = { ...EMPTY, held: { dpb_s_rho_rh: ["B", "m1"] } };

    expect(through(state, hall, sOnly, hall).held.dpb_s_rho_rh).toEqual([
      "B",
      "m1",
    ]);
    // S + ρ sets m₁ too, and takes the hold of B, which it fits.
    const viaRho = through(state, hall, rho, hall);
    expect(viaRho.held.dpb_s_rho).toEqual(["B"]);
    expect(viaRho.held.dpb_s_rho_rh).toEqual(["B", "m1"]);
  });

  test("survive SPB S + ρ + R_H → S + ρ → S + ρ + R_H for the mass S + ρ sets", () => {
    const hallSpb = mode("spb_s_rho_rh", {
      band_mass: 1,
      fermi_energy: -100,
      A: 4e4,
    });
    const state = { ...EMPTY, held: { spb_s_rho_rh: ["band_mass", "A"] } };
    const back = through(state, hallSpb, S_RHO, hallSpb);

    expect(back.held.spb_s_rho).toEqual(["A"]);
    expect(back.held.spb_s_rho_rh).toEqual(["band_mass", "A"]);
  });

  test("a hold, or its release, in a mode that fits the parameter still carries", () => {
    expect(
      through({ ...EMPTY, held: { dpb_s_rho: ["C", "D"] } }, rho, hall).held
        .dpb_s_rho_rh,
    ).toEqual(["C", "D"]);
    // C released in S + ρ + R_H is released in S + ρ too.
    expect(
      through(
        { ...EMPTY, held: { dpb_s_rho: ["C", "D"], dpb_s_rho_rh: ["D"] } },
        hall,
        rho,
      ).held.dpb_s_rho,
    ).toEqual(["D"]);
  });

  test("hold nothing the user did not hold", () => {
    const back = through(
      { ...EMPTY, held: { dpb_s_rho: ["C"] } },
      rho,
      sOnly,
      hall,
      sOnly,
      rho,
    );

    expect(back.held.dpb_s_rho).toEqual(["C"]);
    expect(back.held.dpb_s_rho_rh ?? []).toEqual([]);
    expect(back.held.dpb_s ?? []).toEqual([]);
    expect(through(EMPTY, rho, sOnly, hall, rho).held).toEqual({});
  });
});

test("a mode with no holds of its own keeps its default holds when a hold carries in", () => {
  const kane = mode("kane_s_rho", { kane_gap: 0.3, A: 4e4 });
  const [gap] = kane.parameters;

  if (gap === undefined) {
    throw new Error("Missing the Kane gap");
  }
  kane.parameters[0] = { ...gap, held_by_default: true };
  const spb = mode("spb_s_rho", { A: 4e4 });

  expect(
    carryParameters({ ...EMPTY, held: { spb_s_rho: ["A"] } }, spb, kane).held
      .kane_s_rho,
  ).toEqual(["kane_gap", "A"]);
  // Defaults alone carry nothing new, so nothing is written.
  expect(carryParameters(EMPTY, kane, spb).held).toEqual({});
});
