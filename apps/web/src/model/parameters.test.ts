// @vitest-environment node
import { describe, expect, test } from "vitest";

import { MODELS, THREE_BAND_MODELS } from "../../e2e/support/models";

import {
  bandType,
  editableParameters,
  entryRange,
  explorationBounds,
  withCustomRange,
  withEnergyBounds,
  coreToDisplay,
  isShownValue,
  displayToCore,
  parameterValues,
  shortened,
  sliderStep,
  steppedDisplayValue,
  tidy,
  typedDisplayValue,
  visibleParameters,
  type ParameterDescription,
} from "@/model/parameters";
import type { FitModeDescription, ModelDescription } from "@/model/selection";

const models = MODELS.models as ModelDescription[];

function mode(id: string): FitModeDescription {
  const found = models
    .flatMap((model) => model.fit_modes)
    .find((candidate) => candidate.id === id);
  if (found === undefined) {
    throw new Error(id);
  }
  return found;
}

function parameter(modeId: string, name: string): ParameterDescription {
  const found = mode(modeId).parameters.find((p) => p.name === name);
  if (found === undefined) {
    throw new Error(name);
  }
  return found;
}

const names = (modeId: string, scattering: string | null) =>
  visibleParameters(mode(modeId), scattering).map(({ name }) => name);

describe("visibleParameters", () => {
  test("follow the scattering type", () => {
    expect(names("dpb_s_rho", "acPh")).toEqual([
      "m_eff",
      "band_gap",
      "fermi_energy",
      "A",
      "B",
    ]);
    expect(names("dpb_s_rho", "dis")).toEqual([
      "m_eff",
      "band_gap",
      "fermi_energy",
      "F",
      "G",
    ]);
    expect(names("dpb_s_rho", "ionized")).toEqual([
      "m_eff",
      "band_gap",
      "fermi_energy",
      "A",
      "B",
    ]);
  });

  test("a mode with no choice of scattering shows all its parameters", () => {
    expect(names("spb_s", null)).toEqual(["band_mass", "fermi_energy"]);
    expect(names("dpb_s", null)).toEqual(["m_eff", "band_gap", "fermi_energy"]);
  });

  test("m1 is there only with R_H", () => {
    expect(names("dpb_s_rho_rh", "acPh")).toContain("m1");
    expect(names("dpb_s_rho", "acPh")).not.toContain("m1");
  });
});

describe("parameterValues", () => {
  test("holds every parameter of a mode, in core units, whatever the scattering", () => {
    const values = parameterValues(mode("spb_s_rho"), undefined);

    expect(Object.keys(values)).toEqual([
      "band_mass",
      "fermi_energy",
      "A",
      "C",
      "F",
    ]);
    expect(values.band_mass).toBe(-1);
  });

  test("keeps what was set, including zero", () => {
    expect(parameterValues(mode("dpb_s"), { band_gap: 0 })).toEqual({
      m_eff: 1.01,
      band_gap: 0,
      fermi_energy: -100,
    });
  });
});

describe("conversion", () => {
  test("is direct where the two scales agree", () => {
    const mass = parameter("dpb_s", "m_eff");

    expect(coreToDisplay(mass, 1.01)).toBe(1.01);
    expect(displayToCore(mass, 1.01)).toBe(1.01);
  });

  test("follows the scales where they differ, as for C in SPB", () => {
    const c = scaledParameter();

    expect(coreToDisplay(c, c.core_range.default)).toBe(
      c.display_range.default,
    );
    expect(coreToDisplay(c, c.core_range.maximum)).toBe(
      c.display_range.maximum,
    );
    expect(displayToCore(c, 1.5)).toBe(150);
  });

  test("every default and limit of the contract converts to the other range", () => {
    for (const model of models) {
      for (const { parameters } of model.fit_modes) {
        for (const p of parameters) {
          for (const key of ["minimum", "maximum", "default"] as const) {
            expect(tidy(coreToDisplay(p, p.core_range[key]))).toBe(
              tidy(p.display_range[key]),
            );
            expect(tidy(displayToCore(p, p.display_range[key]))).toBe(
              tidy(p.core_range[key]),
            );
          }
        }
      }
    }
  });
});

describe("displayToCore on whole control units", () => {
  test("gives what the desktop's slider sends, for every position of every parameter", () => {
    const wrong: string[] = [];
    for (const model of models) {
      for (const { id, parameters } of model.fit_modes) {
        // Energies shown in eV have a test of their own below.
        for (const p of parameters.filter(
          ({ display_factor: factor }) => factor === 1,
        )) {
          const { minimum, maximum } = p.value_range;
          const stride = Math.max(1, Math.floor((maximum - minimum) / 5000));
          for (let units = minimum; units <= maximum; units += stride) {
            const display = tidy(
              p.display_scale < 1
                ? units / Math.round(1 / p.display_scale)
                : units * p.display_scale,
            );
            const expected =
              p.fit_scale < 1
                ? units / Math.round(1 / p.fit_scale)
                : units * p.fit_scale;
            if (displayToCore(p, display) !== expected) {
              wrong.push(`${id} ${p.name} ${String(units)}`);
            }
          }
        }
      }
    }
    expect(wrong).toEqual([]);
  });

  test("an energy in eV comes back to the same kelvin", () => {
    const energies = models.flatMap(({ fit_modes: modes }) =>
      modes.flatMap(({ parameters }) =>
        parameters.filter(({ display_unit: unit }) => unit === "eV"),
      ),
    );
    expect(energies.length).toBeGreaterThan(0);
    const wrong: string[] = [];
    for (const p of energies) {
      const { minimum, maximum } = p.core_range;
      for (let kelvin = minimum; kelvin <= maximum; kelvin += 1) {
        if (displayToCore(p, coreToDisplay(p, kelvin)) !== kelvin) {
          wrong.push(`${p.name} ${String(kelvin)}`);
        }
      }
    }
    expect(wrong).toEqual([]);
  });

  test("keeps 2.55 from becoming 254.99999999999997", () => {
    expect(displayToCore(scaledParameter(), 2.55)).toBe(255);
    expect(displayToCore(scaledParameter(), 1.15)).toBe(115);
  });

  test("a value between units stays between them", () => {
    expect(displayToCore(scaledParameter(), 1.234)).toBe(123.4);
  });
});

describe("shortened", () => {
  test("keeps 6 digits, and leaves what fits", () => {
    expect(shortened(1.25646323123)).toBe(1.25646);
    expect(shortened(651.553903512)).toBe(651.554);
    expect(shortened(1000000)).toBe(1000000);
    expect(shortened(1.01)).toBe(1.01);
    expect(shortened(0)).toBe(0);
  });
});

describe("typedDisplayValue", () => {
  // Fitted, so typed within its control: a fixed SPB mass may go further, see entryRange.
  const mass = parameter("spb_s_rho_rh", "band_mass");

  test("takes a number within the range, between steps too", () => {
    expect(typedDisplayValue(mass, "-3")).toBe(-3);
    expect(typedDisplayValue(mass, "3")).toBe(3);
    expect(typedDisplayValue(mass, "1.2345")).toBe(1.2345);
    expect(typedDisplayValue(mass, "1,2345")).toBe(1.2345);
  });

  test("refuses anything else", () => {
    for (const text of ["", " ", "3.01", "-3.01", "abc", "1e400"]) {
      expect(typedDisplayValue(mass, text)).toBeNull();
    }
  });

  test("takes a bound in eV as the screen shows it, as that bound", () => {
    const gap = parameter("dpb_s", "band_gap");
    expect(typedDisplayValue(gap, "0,26")).toBe(gap.display_range.maximum);
    expect(typedDisplayValue(gap, "-0,26")).toBe(gap.display_range.minimum);
    expect(typedDisplayValue(gap, "0,27")).toBeNull();
  });
});

describe("isShownValue", () => {
  test("a fitted energy typed as it shows is no change, and anything else is one", () => {
    const gap = parameter("dpb_s_rho", "band_gap");
    const displayed = coreToDisplay(gap, 1234.567);
    expect(isShownValue(gap, displayed, 0.11)).toBe(true);
    expect(isShownValue(gap, displayed, displayed)).toBe(true);
    expect(isShownValue(gap, displayed, 0.1)).toBe(false);
    expect(isShownValue(gap, displayed, 0.12)).toBe(false);
  });

  test("a value with more digits than its field shows, typed as shown, is no change", () => {
    const mass = parameter("dpb_s_rho", "m_eff");
    expect(isShownValue(mass, 1.2569432, 1.25694)).toBe(true);
    expect(isShownValue(mass, 1.2569432, 1.26)).toBe(false);
  });
});

describe("steppedDisplayValue", () => {
  test("moves by the step, stays in the range, and keeps off a grid", () => {
    const mass = parameter("dpb_s", "m_eff");

    expect(steppedDisplayValue(mass, 1.01, 1)).toBe(1.02);
    expect(steppedDisplayValue(mass, 1.234, -1)).toBe(1.224);
    expect(steppedDisplayValue(mass, 2.995, 1)).toBe(3);
    expect(steppedDisplayValue(mass, -3, -10)).toBe(-3);
  });

  test("G with R_H moves by its large step from a default off that step", () => {
    const g = parameter("dpb_s_rho_rh", "G");

    expect(steppedDisplayValue(g, 1, 1)).toBe(2);
    expect(steppedDisplayValue(g, 1, -1)).toBe(0.5);
  });
});

describe("editableParameters", () => {
  const modeOf = (id: string) =>
    models
      .flatMap(({ fit_modes: modes }) => modes)
      .find((mode) => mode.id === id) as FitModeDescription;
  const names = (id: string, scattering: string | null) =>
    editableParameters(modeOf(id), scattering).map(
      ({ parameter }) => parameter.name,
    );

  test("holds what is fitted, with editable bounds, in this scattering", () => {
    expect(names("dpb_s_rho", "dis")).toEqual([
      "m_eff",
      "band_gap",
      "fermi_energy",
      "F",
      "G",
    ]);
  });

  test("leaves out what a fit does not change", () => {
    // SPB A and F take a researcher's bounds since #261.
    expect(names("spb_s_rho", "acPh")).toEqual(["fermi_energy", "A"]);
    expect(names("spb_s", null)).toEqual(["fermi_energy"]);
  });

  test("gives the bounds of the description", () => {
    const [first] = editableParameters(modeOf("spb_s"), null);
    expect(first?.bounds).toEqual({ lower: -3000, upper: 3000 });
  });
});

describe("withCustomRange", () => {
  const parameter = models
    .flatMap(({ fit_modes: modes }) => modes)
    .flatMap(({ parameters }) => parameters)
    .find(({ name }) => name === "band_gap") as ParameterDescription;

  test("leaves a parameter with no bounds of the user's as it is", () => {
    expect(withCustomRange(parameter, undefined)).toBe(parameter);
  });

  test("sets the range the control uses, and only that", () => {
    const next = withCustomRange(parameter, { lower: 500, upper: 4000 });
    // In eV, as an energy is shown: 500 K and 4000 K.
    expect(next.display_range).toMatchObject({
      minimum: 0.04308666631072589,
      maximum: 0.34469333048580714,
    });
    expect(next.display_range.step).toBe(parameter.display_range.step);
    expect(next.core_range).toEqual(parameter.core_range);
    expect(parameter.display_range.maximum).toBe(0.25851999786435537);
  });
});

// Synthetic metadata keeps generic scale-conversion coverage after C was retired.
function scaledParameter() {
  const base = parameter("spb_s_rho", "A");
  return {
    ...base,
    name: "scaled",
    display_scale: 0.01,
    fit_scale: 1,
    core_range: { minimum: 0, maximum: 300, step: 1, default: 100 },
    display_range: { minimum: 0, maximum: 3, step: 0.01, default: 1 },
  };
}

test("virgin Fermi starts follow configuration, offset and mode without becoming saved edits", () => {
  const selection = {
    parameterization: "explicit_fermi_v1" as const,
    bandConfiguration: "vb_cb" as const,
  };
  for (const id of ["dpb_s", "dpb_s_rho", "dpb_s_rho_rh"]) {
    const description = mode(id);
    const saved = { band_gap: 700 };
    expect(parameterValues(description, saved, selection).fermi_energy).toBe(
      -100,
    );
    expect(
      parameterValues(description, saved, {
        ...selection,
        bandConfiguration: "cb_cb",
      }).fermi_energy,
    ).toBe(100);
    expect(
      parameterValues(description, saved, {
        ...selection,
        bandConfiguration: "vb_vb",
      }).fermi_energy,
    ).toBe(600);
    expect(saved).toEqual({ band_gap: 700 });
  }
  expect(
    parameterValues(mode("dpb_s"), { band_gap: -700 }, selection).fermi_energy,
  ).toBe(-800);
  expect(
    parameterValues(
      mode("dpb_s"),
      { band_gap: -700, fermi_energy: -40 },
      selection,
    ).fermi_energy,
  ).toBe(-40);
  expect(
    parameterValues(mode("dpb_s"), undefined, {
      ...selection,
      parameterization: "explicit_density_v1",
    }).fermi_energy,
  ).toBe(-100);
});

test("scattering overrides add editable structural inputs without changing other laws", () => {
  const base = mode("dpb_s_rho");
  const b = parameter("dpb_s_rho", "B");
  const structural = {
    ...b,
    role: "fixed" as const,
    bounds_editable: false,
    fit_bounds: null,
  };
  const description = {
    ...base,
    parameter_overrides: { ionized: [structural] },
  };
  expect(
    visibleParameters(description, "ionized").find((p) => p.name === "B")?.role,
  ).toBe("fixed");
  expect(
    editableParameters(description, "ionized").some(
      ({ parameter }) => parameter.name === "B",
    ),
  ).toBe(false);
  expect(
    visibleParameters(description, "acPh").find((p) => p.name === "B")?.role,
  ).toBe("fitted");
  const sOnly = {
    ...mode("dpb_s"),
    parameter_overrides: { ionized: [structural] },
  };
  expect(visibleParameters(sOnly, "ionized").some((p) => p.name === "B")).toBe(
    true,
  );
  expect(parameterValues(sOnly, { B: 4 }, { scattering: "ionized" }).B).toBe(4);
});

describe("explorationBounds (#261)", () => {
  test("a 3 eV gap lies inside the preset, outside the historical bounds", () => {
    const gap = parameter("dpb_s", "band_gap");
    const preset = explorationBounds(gap, 1000);
    expect(preset).not.toBeNull();
    expect(coreToDisplay(gap, preset?.upper ?? 0)).toBeCloseTo(5, 10);
    expect(coreToDisplay(gap, preset?.lower ?? 0)).toBeCloseTo(-5, 10);
    const threeEv = displayToCore(gap, 3);
    expect(threeEv).toBeGreaterThan(gap.fit_bounds?.upper ?? Infinity);
    expect(threeEv).toBeLessThan(preset?.upper ?? 0);
    // Its control follows the preset, so the typed 3 eV is taken as it stands.
    expect(
      typedDisplayValue(withCustomRange(gap, preset ?? undefined), "3"),
    ).toBe(3);
    expect(typedDisplayValue(gap, "3")).toBeNull();
  });

  test("a signed mass keeps the branch of its start", () => {
    const ratio = parameter("dpb_s", "m_eff");
    expect(explorationBounds(ratio, 1.01)).toEqual({
      lower: 0.001,
      upper: 1000,
    });
    expect(explorationBounds(ratio, -0.5)).toEqual({
      lower: -1000,
      upper: -0.001,
    });
    const mass = parameter("spb_s_rho_rh", "band_mass");
    expect(explorationBounds(mass, -1)).toEqual({ lower: -100, upper: -0.005 });
    expect(explorationBounds(parameter("dpb_s_rho_rh", "m1"), 1)).toEqual({
      lower: 0.005,
      upper: 100,
    });
  });

  test("SPB amplitudes take bounds, and C has no preset", () => {
    const rows = editableParameters(mode("spb_s_rho"), "acPhDis").map(
      ({ parameter: p }) => [p.name, explorationBounds(p, 1)],
    );
    expect(Object.fromEntries(rows)).toEqual({
      fermi_energy: expect.any(Object) as unknown,
      A: { lower: 0.1, upper: 1e7 },
      C: null,
    });
    expect(explorationBounds(parameter("spb_s_rho", "F"), 1)).toEqual({
      lower: 3e-4,
      upper: 1e5,
    });
  });
});

describe("entryRange", () => {
  test("a fixed SPB mass may be typed up to 100 mₑ of either sign", () => {
    const mass = parameter("spb_s", "band_mass");
    expect(mass.role).toBe("fixed");
    expect(entryRange(mass)).toEqual({ minimum: -100, maximum: 100 });
    expect(typedDisplayValue(mass, "-100")).toBe(-100);
    expect(typedDisplayValue(mass, "42,5")).toBe(42.5);
    expect(typedDisplayValue(mass, "101")).toBeNull();
    // The slider keeps its own range, and a key steps from a typed value without dropping it.
    expect(mass.display_range.maximum).toBe(3);
    expect(steppedDisplayValue(mass, 50, 1)).toBe(50.01);
    expect(steppedDisplayValue(mass, 100, 1)).toBe(100);
  });

  test("a fitted parameter is typed within its control", () => {
    const gap = parameter("dpb_s", "band_gap");
    expect(entryRange(gap)).toEqual({
      minimum: gap.display_range.minimum,
      maximum: gap.display_range.maximum,
    });
  });
});

describe("bandType", () => {
  test("the sign of the SPB mass names its band, and 0 names none", () => {
    for (const id of ["spb_s", "spb_s_rho", "spb_s_rho_rh"]) {
      const mass = parameter(id, "band_mass");
      expect(bandType(mass, 1.01)).toEqual({
        short: "CB",
        name: "Conduction band",
        conduction: true,
      });
      expect(bandType(mass, -0.5)).toEqual({
        short: "VB",
        name: "Valence band",
        conduction: false,
      });
      expect(bandType(mass, 0)).toBeNull();
      expect(bandType(mass, Number.NaN)).toBeNull();
    }
  });

  test("other parameters have no band label", () => {
    expect(bandType(parameter("spb_s", "fermi_energy"), 1)).toBeNull();
    expect(bandType(parameter("dpb_s", "band_gap"), 1)).toBeNull();
  });
});

describe("sliderStep", () => {
  const all = [
    ...(MODELS.models as ModelDescription[]),
    ...(THREE_BAND_MODELS.models as ModelDescription[]),
  ].flatMap((model) =>
    model.fit_modes.flatMap((mode) => [
      ...mode.parameters,
      ...Object.values(mode.parameter_overrides ?? {}).flat(),
    ]),
  );

  test("every mass and mass ratio slides by 0.01, three bands' too", () => {
    const masses = all.filter(
      ({ name }) =>
        ["band_mass", "m_eff", "mass_ratio", "m1"].includes(name) ||
        name.endsWith(".mass_me") ||
        name.endsWith(".mass_ratio"),
    );
    expect(masses.map(({ name }) => name)).toEqual(
      expect.arrayContaining([
        "band_mass",
        "m_eff",
        "b1.mass_me",
        "b2.mass_ratio",
      ]),
    );
    for (const mass of masses) expect(sliderStep(mass)).toBe(0.01);
  });

  test("a step of whole control units stays where it is no coarser", () => {
    const amplitude = all.find(({ name }) => name === "A");
    expect(amplitude && sliderStep(amplitude)).toBe(1);
  });
});

describe("withEnergyBounds", () => {
  // E_F in K, shown in eV.
  const fermi = (lower: number, upper: number, name = "fermi_energy") =>
    ({
      name,
      display_unit: "eV",
      display_factor: 8.617333262e-5,
      display_scale: 1,
      fit_scale: 1,
      bounds_editable: true,
      fit_bounds: { lower, upper },
      display_range: {
        minimum: lower * 8.617333262e-5,
        maximum: upper * 8.617333262e-5,
        step: 0.01,
        default: 0,
      },
    }) as unknown as ParameterDescription;

  test("E_F and band offsets slide over ±3 eV inside wider ranges, and a fit keeps the description's bounds", () => {
    for (const name of ["fermi_energy", "band_offset_k", "b2.edge_offset_k"]) {
      const bounded = withEnergyBounds(fermi(-38000, 38000, name));
      expect(bounded.display_range).toMatchObject({ minimum: -3, maximum: 3 });
      expect(bounded.fit_bounds).toEqual({ lower: -38000, upper: 38000 });
      // A value is typed as far as the fit may take it, past the slider.
      expect(typedDisplayValue(bounded, "3,2")).toBeCloseTo(3.2, 6);
      expect(typedDisplayValue(bounded, "3,4")).toBeNull();
    }
  });

  test("narrower ranges stay, and other parameters are left alone", () => {
    expect(withEnergyBounds(fermi(-3000, 3000)).display_range).toMatchObject({
      minimum: -3000 * 8.617333262e-5,
      maximum: 3000 * 8.617333262e-5,
    });
    expect(
      withEnergyBounds(fermi(-38000, 38000, "kane_gap_ev")).display_range,
    ).toMatchObject({
      minimum: -38000 * 8.617333262e-5,
      maximum: 38000 * 8.617333262e-5,
    });
  });
});
