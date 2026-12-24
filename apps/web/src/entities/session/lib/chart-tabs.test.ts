// @vitest-environment node
import { describe, expect, test } from "vitest";

import { MODELS, THREE_BAND_MODELS } from "@e2e/support/models";
import type { SessionData } from "@entities/measurement/@x/session";
import type { Quantity, Schema } from "@shared/api";

import {
  band2EdgeShown,
  bandGapForTab,
  CHART_TABS,
  chartTabView,
  compositionEdgesForTab,
  derivedKind,
  drawsMeasuredCurves,
} from "./chart-tabs";

const modes = [
  ...(MODELS.models as Schema<"ModelResponse">[]),
  ...(THREE_BAND_MODELS.models as Schema<"ModelResponse">[]),
].flatMap(({ fit_modes }) => fit_modes);

const mode = (id: string): Schema<"FitModeResponse"> => {
  const found = modes.find((candidate) => candidate.id === id);

  if (found === undefined) {
    throw new Error(id);
  }

  return found;
};

// Energies as the core has them, so that expected values stay those of the curves.
const KELVIN = { unit: "K", per_kelvin: 1 };

const NO_INTERPOLATION = {
  enabled: false,
  loading: false,
  values: {},
  failed: [],
  failure: null,
};

const loaded = (...quantities: Quantity[]) => {
  const data: Partial<Record<Quantity, SessionData>> = {};
  for (const quantity of quantities) {
    data[quantity] = {
      measurement: {
        temperature_k: [100],
        values: [2e-6],
        points: 1,
        min_temperature_k: 100,
        max_temperature_k: 100,
      },
      source: { kind: "file", name: "a" },
      extrapolated: false,
      text: "",
    } as unknown as SessionData;
  }

  return { data, interpolation: NO_INTERPOLATION, energy: KELVIN };
};

const answer = (
  curves: Record<string, (number | null)[]>,
): Schema<"CalcResponse"> => ({
  temperature_k: [100],
  curves,
  known_issues: [],
  rmse: {},
});

describe("what a tab asks for", () => {
  test("derived kinds only where a mode offers them", () => {
    expect(derivedKind("seebeck", mode("dpb_s_rho"))).toBeNull();
    expect(derivedKind("chemical_potential", mode("spb_s"))).toBe(
      "chemical_potential",
    );
    expect(derivedKind("bands", mode("dpb_s"))).toBe("seebeck_by_band");
    expect(derivedKind("bands", mode("spb_s_rho"))).toBeNull();
    expect(derivedKind("bands", undefined)).toBeNull();
  });

  test("with no data, the total of S goes with contributions, and S previews", () => {
    expect(drawsMeasuredCurves("bands", mode("dpb_s"), {})).toBe(true);
    expect(drawsMeasuredCurves("bands", mode("spb_s"), {})).toBe(false);
    expect(drawsMeasuredCurves("chemical_potential", mode("dpb_s"), {})).toBe(
      false,
    );
    expect(drawsMeasuredCurves("seebeck", mode("dpb_s"), {})).toBe(true);
  });
});

describe("what a tab draws from the measured request", () => {
  const data = loaded("seebeck").data;

  test("a quantity with data, in the mode", () => {
    expect(drawsMeasuredCurves("seebeck", mode("dpb_s"), data)).toBe(true);
  });

  test("supported model curves need no data; unsupported quantities do not draw", () => {
    expect(drawsMeasuredCurves("resistivity", mode("dpb_s_rho"), data)).toBe(
      true,
    );
    expect(
      drawsMeasuredCurves(
        "resistivity",
        mode("dpb_s"),
        loaded("resistivity").data,
      ),
    ).toBe(false);
  });

  test("not on μ, or on contributions that a mode lacks", () => {
    expect(drawsMeasuredCurves("chemical_potential", mode("dpb_s"), data)).toBe(
      false,
    );
    expect(drawsMeasuredCurves("bands", mode("spb_s"), data)).toBe(false);
    expect(drawsMeasuredCurves("bands", mode("dpb_s"), data)).toBe(true);
  });
});

test("every chart has a span it is drawn within, each its own", () => {
  const limits = CHART_TABS.map(
    (tab) =>
      chartTabView(tab, mode("dpb_s_rho_rh"), loaded(), null, null).yLimit,
  );
  for (const [at, limit] of limits.entries()) {
    expect(limit, CHART_TABS[at]).toBeDefined();
    expect(limit?.min, CHART_TABS[at]).toBeLessThan(limit?.max ?? 0);
  }
});

test("a model curve wholly beyond its chart's span says so", () => {
  const far = answer({ seebeck_v_per_k: [1] });
  const near = answer({ seebeck_v_per_k: [1e-4] });
  const noteOf = (measured: Schema<"CalcResponse">) =>
    chartTabView("seebeck", mode("dpb_s_rho_rh"), loaded(), measured, null)
      .note ?? "";
  // 1 V/K is 10⁶ µV/K, past the span of ±3000 µV/K.
  expect(noteOf(far)).toMatch(/beyond the span/);
  expect(noteOf(near)).not.toMatch(/beyond the span/);
});

describe("tabs of quantities", () => {
  test("supported quantities show model curves without measurements", () => {
    const measured = answer({
      seebeck_v_per_k: [1e-4],
      resistivity_ohm_m: [2e-5],
      hall_m3_per_c: [3e-9],
    });
    for (const tab of ["seebeck", "resistivity", "hall"] as const) {
      const view = chartTabView(
        tab,
        mode("dpb_s_rho_rh"),
        loaded(),
        measured,
        null,
      );
      expect(view.empty).toBeNull();
      expect(view.curves).toHaveLength(1);
      expect(view.measurements).toBeNull();
      expect(view.interpolated).toBeNull();
      expect(
        chartTabView(tab, mode("dpb_s_rho_rh"), loaded(), null, null).empty,
      ).toBeNull();
    }
  });

  test("unsupported quantities explain the fit mode without asking for data", () => {
    const view = chartTabView("hall", mode("dpb_s"), loaded(), null, null);
    expect(view.empty?.text).toContain("not calculated in this fit mode");
    expect(view.curves).toEqual([]);
  });

  test("units are those of the axis", () => {
    const measured = answer({
      seebeck_v_per_k: [1e-4],
      resistivity_ohm_m: [2e-5],
      hall_m3_per_c: [3e-9],
    });
    const state = loaded("seebeck", "resistivity", "hall");
    const at = (tab: Quantity) =>
      chartTabView(tab, mode("dpb_s_rho_rh"), state, measured, null);

    expect(at("seebeck").yAxisTitle).toBe("S, µV/K");
    expect(at("seebeck").curves[0]?.values[0]).toBeCloseTo(100);
    expect(at("seebeck").measurements?.values[0]).toBeCloseTo(2);
    expect(at("resistivity").yAxisTitle).toBe("ρ, µΩ·m");
    expect(at("resistivity").curves[0]?.values[0]).toBeCloseTo(20);
    expect(at("hall").yAxisTitle).toBe("R_H, m³/C");
    expect(at("hall").curves[0]?.values[0]).toBe(3e-9);
    expect(at("hall").measurements?.values[0]).toBe(2e-6);
  });

  test("a gap in a curve stays one", () => {
    const view = chartTabView(
      "seebeck",
      mode("dpb_s"),
      loaded("seebeck"),
      answer({ seebeck_v_per_k: [null] }),
      null,
    );

    expect(view.curves[0]?.values).toEqual([null]);
  });

  test("data the mode does not use show as points, and it says so", () => {
    const view = chartTabView(
      "resistivity",
      mode("dpb_s"),
      loaded("resistivity"),
      answer({ seebeck_v_per_k: [1], resistivity_ohm_m: [1] }),
      null,
    );

    expect(view.empty).toBeNull();
    expect(view.curves).toEqual([]);
    expect(view.measurements).not.toBeNull();
    expect(view.note).toContain("not calculated in this fit mode");
  });

  test("interpolated values are apart from the measured", () => {
    const state = {
      ...loaded("resistivity"),
      interpolation: {
        ...NO_INTERPOLATION,
        enabled: true,
        values: {
          resistivity: {
            temperature_k: [100, 120],
            values: [1e-6, null],
            extrapolated: false,
            range_limited: false,
            measured_points_in_range: 1,
            underdetermined: false,
          },
        },
      },
    };

    const view = chartTabView(
      "resistivity",
      mode("dpb_s_rho"),
      state,
      null,
      null,
    );

    expect(view.interpolated?.values[0]).toBeCloseTo(1);
    expect(view.interpolated?.values[1]).toBeNull();
    expect(view.measurements?.temperatureK).toEqual([100]);
  });
});

describe("the chemical potential", () => {
  const derived = answer({ chemical_potential_k: [-90] });

  test("needs no data, and draws in K with no scale", () => {
    const view = chartTabView(
      "chemical_potential",
      mode("spb_s"),
      loaded(),
      null,
      derived,
    );

    expect(view.empty).toBeNull();
    expect(view.yAxisTitle).toBe("μ, K");
    expect(view.curves[0]?.values).toEqual([-90]);
  });

  test("one band has one edge at 0", () => {
    const view = chartTabView(
      "chemical_potential",
      mode("spb_s"),
      loaded(),
      null,
      derived,
    );

    expect(view.referenceLines).toEqual([{ value: 0, label: "band edge" }]);
  });

  test("two bands have E_g from the current value, or its default", () => {
    const at = (band_gap?: number) =>
      chartTabView(
        "chemical_potential",
        mode("dpb_s"),
        {
          ...loaded(),
          bandGapK: bandGapForTab(
            "chemical_potential",
            mode("dpb_s"),
            band_gap === undefined ? {} : { dpb_s: { band_gap } },
            { model: "dpb" },
          ),
        },
        null,
        derived,
      ).referenceLines;

    expect(at()).toEqual([
      { value: 0, label: "band 1 top" },
      { value: 1000, label: "band 2 bottom (E_g)" },
    ]);
    expect(at(750)[1]?.value).toBe(750);
  });

  test("a made-up two-band model draws band 2 from the parameter its description names", () => {
    const dpb = mode("dpb_s");
    const renamed: Schema<"FitModeResponse"> = {
      ...dpb,
      parameters: dpb.parameters.map((parameter) =>
        parameter.name === "band_gap"
          ? { ...parameter, name: "delta" }
          : parameter,
      ),
      band_2_edge: "delta",
    };
    const lines = (parameters: Parameters<typeof bandGapForTab>[2]) =>
      chartTabView(
        "chemical_potential",
        renamed,
        {
          ...loaded(),
          bandGapK: bandGapForTab("chemical_potential", renamed, parameters, {
            model: "dpb",
          }),
        },
        null,
        derived,
      ).referenceLines;

    expect(lines({})).toEqual([
      { value: 0, label: "band 1 top" },
      { value: 1000, label: "band 2 bottom (E_g)" },
    ]);
    expect(lines({ dpb_s: { delta: 640 } })[1]?.value).toBe(640);
  });

  test("a parameter called band_gap places nothing unless the description names it", () => {
    const unnamed: Schema<"FitModeResponse"> = {
      ...mode("dpb_s"),
      band_2_edge: null,
    };
    expect(
      bandGapForTab(
        "chemical_potential",
        unnamed,
        { dpb_s: { band_gap: 750 } },
        { model: "dpb" },
      ),
    ).toBeUndefined();
  });

  test("the band diagram shows E_g of the parameter the description names, in eV", () => {
    const dpb = mode("dpb_s");
    const renamed: Schema<"FitModeResponse"> = {
      ...dpb,
      parameters: dpb.parameters.map((parameter) =>
        parameter.name === "band_gap"
          ? { ...parameter, name: "delta" }
          : parameter,
      ),
      band_2_edge: "delta",
    };
    const shownForDpb = band2EdgeShown(dpb, {});
    expect(shownForDpb).toBeDefined();
    // The same as DPB's own, as only the name changed: 1000 K, in eV to the field's step.
    expect(band2EdgeShown(renamed, {})).toBe(shownForDpb);
    expect(band2EdgeShown(renamed, { dpb_s: { delta: 2000 } })).toBe(
      band2EdgeShown(dpb, { dpb_s: { band_gap: 2000 } }),
    );
  });

  test("a mode with one band shows no E_g", () => {
    expect(band2EdgeShown(mode("spb_s"), {})).toBeUndefined();
    expect(band2EdgeShown(undefined, {})).toBeUndefined();
  });

  test("other tabs do not follow E_g", () => {
    expect(
      bandGapForTab(
        "seebeck",
        mode("dpb_s"),
        { dpb_s: { band_gap: 750 } },
        { model: "dpb" },
      ),
    ).toBeUndefined();
  });

  test("a band edge that moves with temperature is a curve, not a line", () => {
    const bandGapK = bandGapForTab(
      "chemical_potential",
      mode("dpb_s"),
      { dpb_s: { band_gap: 750 } },
      {
        model: "dpb",
        parameterization: "explicit_potential_v1",
        bandOffsetSlopeEvPerK: 2e-4,
      },
    );
    expect(bandGapK).toBeUndefined();
    const view = chartTabView(
      "chemical_potential",
      mode("dpb_s"),
      { ...loaded(), bandGapK },
      null,
      { ...derived, curves: { ...derived.curves, band_2_edge_k: [700, 800] } },
    );
    expect(view.referenceLines).toEqual([{ value: 0, label: "band 1 edge" }]);
    expect(view.curves.at(-1)).toMatchObject({
      id: "band_2_edge_k",
      label: "band 2 edge (Δ)",
      values: [700, 800],
      dashed: true,
    });
  });

  test("a curve of another tab draws nothing", () => {
    const view = chartTabView(
      "chemical_potential",
      mode("dpb_s"),
      loaded(),
      null,
      answer({ seebeck_band_1_v_per_k: [1] }),
    );

    expect(view.curves).toEqual([]);
  });
});

describe("band contributions", () => {
  test("say DPB only in SPB, from the mode's reason", () => {
    const view = chartTabView("bands", mode("spb_s"), loaded(), null, null);

    expect(view.empty?.title).toBe("DPB only");
  });

  test("another reason has a general text", () => {
    const changed = {
      ...mode("dpb_s"),
      curves: mode("dpb_s").curves.map((curve) =>
        curve.kind === "seebeck_by_band"
          ? { ...curve, available: false, reason: "not_provided" }
          : curve,
      ),
    };

    expect(
      chartTabView("bands", changed, loaded(), null, null).empty?.title,
    ).toBe("Not available in this mode");
  });

  test("draw the total and each band, in µV/K", () => {
    const view = chartTabView(
      "bands",
      mode("dpb_s"),
      loaded(),
      answer({ seebeck_v_per_k: [1e-4] }),
      answer({
        seebeck_band_1_v_per_k: [2e-4],
        seebeck_band_2_v_per_k: [-1e-4],
      }),
    );

    expect(view.curves.map(({ label }) => label)).toEqual([
      "Total S",
      "band 1 contribution",
      "band 2 contribution",
    ]);
    expect(view.curves.map(({ dashed }) => dashed === true)).toEqual([
      false,
      true,
      true,
    ]);
    expect(view.curves[1]?.values[0]).toBeCloseTo(200);
    expect(view.curves[2]?.values[0]).toBeCloseTo(-100);
  });
});

describe("the band diagram", () => {
  const DIAGRAM: Schema<"BandDiagramResponse"> = {
    wavevector_nm_inv: [-2, 0, 2],
    curves: {
      band_1_energy_k: [-1, 0, -1],
      something_new_k: [1, 2, 1],
      fermi_energy_k: [5, 5, 5],
    },
    known_issues: ["made_up"],
    reference_mass_assumed: true,
    energy_window_k: [-10, 20],
  };
  const view = (diagram: Schema<"BandDiagramResponse"> | null) =>
    chartTabView(
      "band_diagram",
      mode("dpb_s"),
      { data: {}, interpolation: NO_INTERPOLATION, energy: KELVIN },
      null,
      null,
      diagram,
    );

  test("draws each curve by its name over k, with E_F dashed", () => {
    const { curves, xAxis, yAxisTitle, measurements, empty } = view(DIAGRAM);

    expect(curves.map(({ label }) => label)).toEqual([
      "Band 1",
      "something_new_k",
      "E_F",
    ]);
    expect(curves.map(({ dashed }) => dashed)).toEqual([false, false, true]);
    expect(curves[0]?.temperatureK).toEqual([-2, 0, 2]);
    expect(xAxis).toEqual({ title: "k", scale: false, span: [-2, 2] });
    expect(yAxisTitle).toBe("E, K");
    expect(measurements).toBeNull();
    expect(empty).toBeNull();
  });

  test("cuts the energy axis to the server's window, in the display unit", () => {
    expect(view(DIAGRAM).yLimit).toEqual({ min: -10, max: 20 });
    const inMilli = chartTabView(
      "band_diagram",
      mode("dpb_s"),
      {
        data: {},
        interpolation: NO_INTERPOLATION,
        energy: { unit: "mK", per_kelvin: 1000 },
      },
      null,
      null,
      DIAGRAM,
    );
    expect(inMilli.yLimit).toEqual({ min: -10000, max: 20000 });
  });

  test("before an answer, keeps the wide energy limit", () => {
    expect(view(null).yLimit?.max).toBeGreaterThan(1e5);
  });

  test("explicit diagram draws k without numbers and intrinsic Fermi endpoints", () => {
    const { curves, xAxis } = chartTabView(
      "band_diagram",
      mode("dpb_s"),
      {
        data: {},
        interpolation: NO_INTERPOLATION,
        energy: KELVIN,
        bandConfiguration: "vb_cb",
      },
      null,
      null,
      {
        ...DIAGRAM,
        curves: {
          band_1_k: [0, 1, 0],
          fermi_energy_lower_k: [0, 0, 0],
          fermi_energy_upper_k: [100, 100, 100],
        },
      },
    );
    expect(xAxis).toEqual({ title: "k", scale: false, span: [-2, 2] });
    expect(
      curves.slice(1).map(({ label, dashed }) => ({ label, dashed })),
    ).toEqual([
      { label: "E_F lower endpoint", dashed: true },
      { label: "E_F upper endpoint", dashed: true },
    ]);
  });

  test("explicit Fermi diagram uses a shared schematic k axis and one supplied E_F line", () => {
    const { curves, xAxis } = chartTabView(
      "band_diagram",
      mode("dpb_s"),
      {
        data: {},
        interpolation: NO_INTERPOLATION,
        energy: KELVIN,
        bandConfiguration: "vb_cb",
        parameterization: "explicit_fermi_v1",
      },
      null,
      null,
      {
        ...DIAGRAM,
        curves: {
          band_1_energy_k: [-1, 0, -1],
          band_2_energy_k: [101, 100, 101],
          fermi_energy_k: [40, 40, 40],
          fermi_energy_lower_k: [0, 0, 0],
          fermi_energy_upper_k: [100, 100, 100],
        },
      },
    );
    expect(xAxis).toEqual({ title: "k", scale: false, span: [-2, 2] });
    expect(curves.map(({ label }) => label)).toEqual([
      "Band 1 (VB)",
      "Band 2 (CB)",
      "E_F",
    ]);
    expect(curves.map(({ temperatureK }) => temperatureK)).toEqual([
      [-2, 0, 2],
      [-2, 0, 2],
      [-2, 0, 2],
    ]);
    expect(
      curves.filter(({ dashed }) => dashed).map(({ values }) => values),
    ).toEqual([[40, 40, 40]]);
  });

  test("explains the assumed mass alongside any known issue", () => {
    const { note } = view(DIAGRAM);

    expect(note).toContain("so it is assumed to be mₑ");
    expect(note).toContain("Unreliable: A known error applies");
    expect(note).not.toContain("made_up");
  });

  test("says nothing when the mass is supplied and there are no flags", () => {
    expect(
      view({ ...DIAGRAM, known_issues: [], reference_mass_assumed: false })
        .note,
    ).toBe("");
  });

  test("before an answer, shows the wavevector axis without any curves", () => {
    const { curves, xAxis, note } = view(null);

    expect(curves).toEqual([]);
    expect(xAxis).toEqual({ title: "k", scale: false, span: [-2, 2] });
    expect(note).toBe("");
  });

  test("asks for no curves of temperature", () => {
    expect(derivedKind("band_diagram", mode("dpb_s"))).toBeNull();
    expect(drawsMeasuredCurves("band_diagram", mode("dpb_s"), {})).toBe(false);
  });
});

describe("the additional graphs", () => {
  const TABS = {
    chemical_potential: "chemical_potential",
    conductivity: "electrical_conductivity",
    thermal_conductivity: "thermal_conductivity",
    bands: "seebeck_by_band",
    carrier_concentration: "carrier_concentration_by_band",
  } as const;
  const state = { data: {}, interpolation: NO_INTERPOLATION, energy: KELVIN };
  // The columns each graph draws, so that a graph with another kind's answer draws nothing.
  const COLUMNS = {
    chemical_potential: ["chemical_potential_k"],
    conductivity: ["electrical_conductivity_s_per_m"],
    thermal_conductivity: ["thermal_conductivity_w_per_m_k"],
    bands: [
      "seebeck_v_per_k",
      "seebeck_band_1_v_per_k",
      "seebeck_band_2_v_per_k",
    ],
    carrier_concentration: [
      "carrier_concentration_band_1_per_cm3",
      "carrier_concentration_band_2_per_cm3",
    ],
  };
  // One answer of a kind holds only its own columns, as the API's does.
  const answerOf = (columns: readonly string[]): Schema<"CalcResponse"> => ({
    temperature_k: [100],
    curves: Object.fromEntries(columns.map((column) => [column, [1]])),
    known_issues: [],
    rmse: {},
  });

  // Every model, mode and graph: a chart where the API offers the curve, and why not where not.
  for (const fitMode of modes) {
    for (const [tab, kind] of Object.entries(TABS)) {
      test(`${fitMode.id}: ${tab}`, () => {
        const offered = fitMode.curves.find((curve) => curve.kind === kind);
        const columns = COLUMNS[tab as keyof typeof TABS];
        const view = chartTabView(
          tab as keyof typeof TABS,
          fitMode,
          state,
          answerOf(["seebeck_v_per_k"]),
          answerOf(columns.filter((column) => column !== "seebeck_v_per_k")),
        );

        if (offered?.available === true) {
          expect(view.empty).toBeNull();
          expect(view.curves.map(({ id }) => id)).toEqual(columns);
        } else {
          expect(view.empty?.title).not.toBe("Not available in this mode");
        }
      });
    }
  }

  test("κ_e draws its curve in W/(m·K), and says the lattice is left out", () => {
    const view = chartTabView(
      "thermal_conductivity",
      mode("dpb_s_rho"),
      { data: {}, interpolation: NO_INTERPOLATION, energy: KELVIN },
      null,
      {
        temperature_k: [100, 200],
        curves: { thermal_conductivity_w_per_m_k: [0.5, 1] },
        known_issues: [],
        rmse: {},
      },
    );
    expect(view.yAxisTitle).toBe("κ_e, W/(m·K)");
    expect(view.curves.map(({ values }) => values)).toEqual([[0.5, 1]]);
    expect(view.note).toMatch(/lattice part is not modelled/);
  });

  test("κ_e from the model L sits beside κ_e from the constant L₀", () => {
    const view = chartTabView(
      "thermal_conductivity",
      mode("dpb_s_rho"),
      { data: {}, interpolation: NO_INTERPOLATION, energy: KELVIN },
      null,
      {
        temperature_k: [100, 200],
        curves: {
          thermal_conductivity_w_per_m_k: [0.5, 1],
          thermal_conductivity_sommerfeld_w_per_m_k: [0.4, 0.6],
        },
        known_issues: [],
        rmse: {},
      },
    );
    expect(view.curves.map(({ label }) => label)).toEqual([
      "κ_e = LσT",
      "κ_e = L₀σT, L₀ constant",
    ]);
    expect(view.curves.map(({ dashed }) => dashed === true)).toEqual([
      false,
      true,
    ]);
    expect(view.note).toContain("L₀");
  });

  describe("L(T)", () => {
    const at = (id: string, curves: Record<string, number[]>) =>
      chartTabView(
        "lorenz_number",
        mode(id),
        { data: {}, interpolation: NO_INTERPOLATION, energy: KELVIN },
        null,
        { temperature_k: [100, 200], curves, known_issues: [], rmse: {} },
      );

    test("one band draws absolute L on a readable SI scale", () => {
      const view = at("spb_s_rho", {
        lorenz_number_w_ohm_per_k2: [2.44e-8, 1.22e-8],
      });
      expect(view.yAxisTitle).toBe("L / (10⁻⁸ W·Ω/K²)");
      expect(view.curves.map(({ label }) => label)).toEqual(["L"]);
      expect(view.curves[0]?.values).toEqual([2.44, 1.22]);
      expect(view.description).toContain("10⁻⁸ W·Ω/K²");
      expect(view.note).toContain("L₀ = π²/3 (k_B/e)²");
    });

    test("two bands say which line is L and which each band's", () => {
      const view = at("dpb_s_rho", {
        lorenz_number_w_ohm_per_k2: [5e-8, 8e-8],
        lorenz_number_band_1_w_ohm_per_k2: [2e-8, 2e-8],
        lorenz_number_band_2_w_ohm_per_k2: [2e-8, 2e-8],
      });
      expect(view.curves.map(({ label }) => label)).toEqual([
        "L",
        "band 1",
        "band 2",
      ]);
      expect(view.curves.map(({ dashed }) => dashed === true)).toEqual([
        false,
        true,
        true,
      ]);
      expect(view.curves.map(({ values }) => values)).toEqual([
        [5, 8],
        [2, 2],
        [2, 2],
      ]);
      // Where the bipolar part went needs saying on screen.
      expect(view.note).toContain("leaves out the bipolar heat current");
    });

    test("two bands leave the bipolar part off L, and draw both limits", () => {
      const view = at("dpb_s_rho", {
        lorenz_number_w_ohm_per_k2: [5e-8, 8e-8],
        lorenz_number_band_1_w_ohm_per_k2: [2e-8, 2e-8],
        lorenz_number_band_2_w_ohm_per_k2: [2e-8, 2e-8],
        lorenz_number_degenerate_limit_w_ohm_per_k2: [2.44e-8, 2.44e-8],
        lorenz_number_nondegenerate_limit_w_ohm_per_k2: [1.49e-8, 1.49e-8],
      });
      expect(view.curves.map(({ label }) => label)).toEqual([
        "L",
        "band 1",
        "band 2",
      ]);
      expect(view.referenceLines.map(({ label }) => label)).toEqual([
        "degenerate limit",
        "nondegenerate limit",
      ]);
      // Nondegenerate bands lie on the lower line, so its label sits under it.
      expect(view.referenceLines.map(({ labelBelow }) => labelBelow)).toEqual([
        undefined,
        true,
      ]);
      expect(view.referenceLines[0]?.value).toBeCloseTo(2.44, 12);
      expect(view.referenceLines[1]?.value).toBeCloseTo(1.49, 12);
    });

    test("SKB draws its nondegenerate limit as a curve that falls with T", () => {
      const view = at("skb_s_rho", {
        lorenz_number_w_ohm_per_k2: [1.4e-8, 1.3e-8],
        lorenz_number_degenerate_limit_w_ohm_per_k2: [2.44e-8, 2.44e-8],
        lorenz_number_nondegenerate_limit_w_ohm_per_k2: [1.336e-8, 1.208e-8],
      });
      const [degenerate, nondegenerate] = view.referenceLines;
      expect(degenerate?.curve).toBeUndefined();
      expect(nondegenerate?.label).toBe("nondegenerate limit");
      expect(nondegenerate?.labelBelow).toBe(true);
      expect(nondegenerate?.curve?.temperatureK).toEqual([100, 200]);
      expect(nondegenerate?.curve?.values[0]).toBeCloseTo(1.336, 12);
      expect(nondegenerate?.curve?.values[1]).toBeCloseTo(1.208, 12);
      // The label goes at the last point.
      expect(nondegenerate?.value).toBeCloseTo(1.208, 12);
      expect(view.note).toContain("nondegenerate limit at this E_K");
    });

    test("Kane + parabolic names its lower line as the parabolic band's", () => {
      const view = at("kpb_s_rho", {
        lorenz_number_w_ohm_per_k2: [1.6e-8, 1.7e-8],
        lorenz_number_band_1_w_ohm_per_k2: [1.4e-8, 1.4e-8],
        lorenz_number_band_2_w_ohm_per_k2: [1.9e-8, 1.9e-8],
        lorenz_number_degenerate_limit_w_ohm_per_k2: [2.44e-8, 2.44e-8],
        lorenz_number_nondegenerate_limit_w_ohm_per_k2: [1.49e-8, 1.49e-8],
      });
      expect(view.referenceLines.map(({ label }) => label)).toEqual([
        "degenerate limit",
        "nondegenerate limit, parabolic band",
      ]);
      expect(
        view.referenceLines.every(({ curve }) => curve === undefined),
      ).toBe(true);
      expect(view.note).toContain("Kane band's limit is lower");
    });

    test("is asked for where κ_e is, and says why not where it is not", () => {
      for (const id of [
        "spb_s_rho",
        "spb_s_rho_rh",
        "dpb_s_rho",
        "dpb_s_rho_rh",
      ]) {
        expect(derivedKind("lorenz_number", mode(id)), id).toBe(
          "lorenz_number",
        );
      }
      for (const id of ["spb_s", "dpb_s"]) {
        expect(derivedKind("lorenz_number", mode(id)), id).toBeNull();
        expect(at(id, {}).empty?.title, id).toBe("Needs ρ(T)");
      }
    });
  });

  test("n says it is relative with no R_H data, and not with them", () => {
    const result = {
      temperature_k: [100],
      curves: {
        carrier_concentration_band_1_per_cm3: [-1e19],
        carrier_concentration_band_2_per_cm3: [2e19],
      },
      known_issues: [],
      rmse: {},
    } satisfies Schema<"CalcResponse">;
    const view = (id: string) =>
      chartTabView(
        "carrier_concentration",
        mode(id),
        { data: {}, interpolation: NO_INTERPOLATION, energy: KELVIN },
        null,
        result,
      );
    expect(view("dpb_s_rho").note).toMatch(/uses m₁ = 1/);
    expect(view("dpb_s_rho_rh").note).toBeNull();
    expect(view("dpb_s_rho_rh").curves.map(({ label }) => label)).toEqual([
      "band 1, holes (h⁺)",
      "band 2, electrons (e⁻)",
    ]);
    // Magnitudes on a log axis, as holes come negative.
    expect(view("dpb_s_rho_rh").yAxisLog).toBe(true);
    expect(view("dpb_s_rho_rh").curves.map(({ values }) => values)).toEqual([
      [1e19],
      [2e19],
    ]);
  });

  test("κ_bip draws itself and κ_e + κ_bip, and a single band has none", () => {
    const answer = (
      curves: Schema<"CalcResponse">["curves"],
    ): Schema<"CalcResponse"> => ({
      temperature_k: [300, 600],
      curves,
      known_issues: [],
      rmse: {},
    });
    const two = chartTabView(
      "bipolar_thermal_conductivity",
      mode("dpb_s_rho"),
      state,
      null,
      answer({
        thermal_conductivity_w_per_m_k: [0.5, 1],
        thermal_conductivity_bipolar_w_per_m_k: [0.25, null],
        thermal_conductivity_sommerfeld_w_per_m_k: [0.4, 0.6],
      }),
    );
    expect(two.empty).toBeNull();
    expect(two.curves.map(({ label }) => label)).toEqual([
      "κ_bip",
      "κ_e + κ_bip",
    ]);
    expect(two.curves.map(({ values }) => values)).toEqual([
      [0.25, null],
      [0.75, null],
    ]);
    const one = chartTabView(
      "bipolar_thermal_conductivity",
      mode("spb_s_rho"),
      state,
      null,
      answer({ thermal_conductivity_w_per_m_k: [0.5, 1] }),
    );
    expect(one.empty?.title).toBe("One band");
    expect(one.curves).toEqual([]);
  });

  test("each reason says why", () => {
    const empty = (id: string, tab: keyof typeof TABS) =>
      chartTabView(tab, mode(id), state, null, null).empty?.title;
    expect(empty("dpb_s", "conductivity")).toBe("Needs ρ(T)");
    expect(empty("spb_s", "thermal_conductivity")).toBe("Needs ρ(T)");
    expect(empty("spb_s_rho", "bands")).toBe("DPB only");
    expect(empty("spb_s_rho", "carrier_concentration")).toBe("Not in SeeBand");
  });
});

describe("the points of σ", () => {
  const derived = {
    temperature_k: [100, 200],
    curves: { electrical_conductivity_s_per_m: [1e5, 9e4] },
    known_issues: [],
    rmse: {},
  };
  const answerAt = (temperatureK: number[]): Schema<"CalcResponse"> => ({
    temperature_k: [100, 200],
    curves: {},
    known_issues: [],
    rmse: {},
    measured_points: {
      electrical_conductivity_s_per_m: {
        temperature_k: temperatureK,
        values: temperatureK.map(() => 5e4),
      },
    },
  });
  // The loaded ρ is at 100 K, and its interpolated values at 100 and 120 K.
  const interpolated = {
    ...NO_INTERPOLATION,
    enabled: true,
    values: {
      resistivity: {
        temperature_k: [100, 120],
        values: [2e-6, 2.1e-6],
        extrapolated: false,
        range_limited: false,
        measured_points_in_range: 1,
        underdetermined: false,
      },
    },
  };
  const view = (
    answer: Schema<"CalcResponse"> | null,
    interpolation = NO_INTERPOLATION,
  ) =>
    chartTabView(
      "conductivity",
      mode("dpb_s_rho"),
      { data: loaded("resistivity").data, interpolation, energy: KELVIN },
      answer,
      derived,
    );

  test("are the server's 1/ρ of the data, beside the model's line", () => {
    const shown = view(answerAt([100]));
    expect(shown.measurements).toEqual({
      label: "1/ρ of the data",
      temperatureK: [100],
      values: [5e4],
    });
    expect(shown.curves).toHaveLength(1);
    expect(shown.note).toMatch(
      /^Points are 1\/ρ of the ρ data in the fit range/,
    );
  });

  test("are named by the data they are at, not by the switch", () => {
    expect(view(answerAt([100, 120]), interpolated).measurements?.label).toBe(
      "1/ρ of the interpolated data",
    );
    // Points of the measured data while the interpolated ones are on their way.
    expect(view(answerAt([100, 150]), interpolated).measurements).toBeNull();
    // And the other way round, after the switch goes off.
    expect(view(answerAt([100, 120])).measurements).toBeNull();
  });

  test("with the switch on and no interpolated ρ, the chart is the model alone", () => {
    const shown = view(answerAt([100]), { ...NO_INTERPOLATION, enabled: true });
    expect(shown.measurements).toBeNull();
    expect(shown.note).toMatch(/^The model's σ only/);
  });

  test("with no answer, the chart is the model alone and says so", () => {
    const shown = view(null);
    expect(shown.measurements).toBeNull();
    expect(shown.note).toMatch(/^The model's σ only/);
  });

  test("need the measured request only with ρ data in the mode", () => {
    expect(
      drawsMeasuredCurves(
        "conductivity",
        mode("dpb_s_rho"),
        loaded("resistivity").data,
      ),
    ).toBe(true);
    expect(drawsMeasuredCurves("conductivity", mode("dpb_s_rho"), {})).toBe(
      false,
    );
    expect(
      drawsMeasuredCurves(
        "conductivity",
        mode("dpb_s"),
        loaded("resistivity").data,
      ),
    ).toBe(false);
  });
});

describe("ρ from a σ file", () => {
  const fromSigma = () => {
    const state = loaded("resistivity");
    const entry = state.data.resistivity;

    if (entry === undefined) {
      throw new Error("no data");
    }
    entry.measurement.loaded_as = "conductivity";

    return state;
  };

  test("names its points 1/σ and says the fit uses them", () => {
    const view = chartTabView(
      "resistivity",
      mode("dpb_s_rho"),
      fromSigma(),
      null,
      null,
    );
    expect(view.measurements?.label).toBe("1/σ of the σ data");
    expect(view.note).toMatch(/^Points are 1\/σ of the loaded σ data/);
  });

  test("still says first when the mode has no ρ", () => {
    const view = chartTabView(
      "resistivity",
      mode("dpb_s"),
      fromSigma(),
      null,
      null,
    );
    expect(view.note).toBe(
      chartTabView(
        "resistivity",
        mode("dpb_s"),
        loaded("resistivity"),
        null,
        null,
      ).note,
    );
  });

  test("shows the σ data on the σ chart", () => {
    const view = chartTabView(
      "conductivity",
      mode("dpb_s_rho"),
      fromSigma(),
      {
        temperature_k: [100],
        curves: {},
        known_issues: [],
        rmse: {},
        measured_points: {
          electrical_conductivity_s_per_m: {
            temperature_k: [100],
            values: [5e5],
          },
        },
      },
      null,
    );
    expect(view.measurements?.label).toBe("σ data");
    expect(view.note).toMatch(/^Points are the loaded σ data in the fit range/);
  });
});

test("a current response draws enabled quantities even when only another quantity has measurements", () => {
  const view = chartTabView(
    "seebeck",
    mode("dpb_s_rho"),
    loaded("resistivity"),
    {
      temperature_k: [100, 200, 300],
      curves: { seebeck_v_per_k: [1e-5, null, 3e-5] },
      known_issues: [],
      rmse: {},
      issues: [
        {
          scope: "curve",
          quantity: "seebeck_v_per_k",
          temperature_k: [200],
          code: "non_finite_result",
        },
      ],
    },
    null,
  );
  expect(view.empty).toBeNull();
  expect(view.measurements).toBeNull();
  expect(view.curves[0]?.values).toEqual([10, null, 30]);
  expect(view.note).toContain("unavailable at 200 K");
  expect(view.note).toContain("non-finite value");
});

describe("a quantity tab with no data says why it has no curve", () => {
  test("while the model descriptions load", () => {
    const view = chartTabView("seebeck", undefined, loaded(), null, null);
    expect(view.empty?.title).toBe("Loading the model");
    expect(view.empty?.text).not.toContain("not calculated");
  });

  test("when no request can go out", () => {
    const disabled = { ...mode("dpb_s"), disabled: true };
    expect(
      chartTabView("seebeck", disabled, loaded(), null, null).empty?.title,
    ).toBe("No model curve");
    const noRange = { ...loaded(), temperatureRangeSet: false };
    expect(
      chartTabView("seebeck", mode("dpb_s"), noRange, null, null).empty?.title,
    ).toBe("No model curve");
  });

  test("and previews the curve otherwise", () => {
    expect(
      chartTabView("seebeck", mode("dpb_s"), loaded(), null, null).empty,
    ).toBeNull();
  });
});

describe("three bands", () => {
  const bands = [
    { type: "vb", valleys: 1 },
    { type: "cb", valleys: 1 },
    { type: "vb", valleys: 1 },
  ] as const;
  const state = {
    data: {},
    interpolation: NO_INTERPOLATION,
    energy: KELVIN,
    parameterization: "band_composition_v1" as const,
    bands,
  };
  const result = (
    curves: Record<string, number[]>,
  ): Schema<"CalcResponse"> => ({
    temperature_k: [100, 200],
    curves,
    known_issues: [],
    rmse: {},
  });

  test("name each band by its type, and draw band 3 apart from the total", () => {
    const view = chartTabView(
      "lorenz_number",
      mode("tpb_s_rho"),
      state,
      null,
      result({
        lorenz_number_w_ohm_per_k2: [2e-8, 2e-8],
        lorenz_number_band_1_w_ohm_per_k2: [2e-8, 2e-8],
        lorenz_number_band_2_w_ohm_per_k2: [2e-8, 2e-8],
        lorenz_number_band_3_w_ohm_per_k2: [2e-8, 2e-8],
      }),
    );
    expect(view.curves.map(({ label }) => label)).toEqual([
      "L",
      "band 1 (VB)",
      "band 2 (CB)",
      "band 3 (VB)",
    ]);
    expect(view.curves.map(({ color }) => color)).toEqual([
      "blue",
      "orange",
      "teal",
      "purple",
    ]);
    expect(view.note).toContain("w₃L₃");
  });

  test("μ has a line at each band's edge, named by its type", () => {
    const view = chartTabView(
      "chemical_potential",
      mode("tpb_s_rho"),
      { ...state, bandGapK: 500, bandEdgesK: [0, 500, -400] },
      null,
      answer({ chemical_potential_k: [-90] }),
    );
    expect(view.referenceLines).toEqual([
      { value: 0, label: "band 1 top (VB)" },
      { value: 500, label: "band 2 bottom (CB)" },
      { value: -400, label: "band 3 top (VB)" },
    ]);
  });

  test("μ's edges come from the current offsets, for that tab only", () => {
    const tpb = mode("tpb_s_rho");
    const parameters = {
      tpb_s_rho: { "b2.edge_offset_k": 700, "b3.edge_offset_k": -250 },
    };
    expect(
      compositionEdgesForTab("chemical_potential", tpb, parameters),
    ).toEqual([0, 700, -250]);
    expect(compositionEdgesForTab("seebeck", tpb, parameters)).toBeUndefined();
  });
});

test("a curve gap wholly beyond the fit range has no note", () => {
  const answer = (gapK: number) =>
    chartTabView(
      "seebeck",
      mode("dpb_s_rho"),
      { ...loaded("resistivity"), fitRange: { minK: 150, maxK: 300 } },
      {
        temperature_k: [1, 200, 300],
        curves: { seebeck_v_per_k: [null, 2e-5, 3e-5] },
        known_issues: [],
        rmse: {},
        issues: [
          {
            scope: "curve",
            quantity: "seebeck_v_per_k",
            temperature_k: [gapK],
            code: "no_carriers",
          },
        ],
      },
      null,
    ).note;

  expect(answer(1) ?? "").not.toContain("unavailable");
  expect(answer(200)).toContain("unavailable at 200 K");
});
