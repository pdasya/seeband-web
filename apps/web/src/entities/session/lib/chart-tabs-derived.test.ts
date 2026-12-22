// @vitest-environment node
import { describe, expect, test } from "vitest";

import { MODELS } from "@e2e/support/models";
import type { SessionData } from "@entities/measurement/@x/session";
// The CSV of a chart is the export feature's; these tests build its views here.
import { chartCsv } from "@features/export";
import type { Schema } from "@shared/api";

import { chartTabView, SWEEP_TABS } from "./chart-tabs";

const modes = (MODELS.models as Schema<"ModelResponse">[]).flatMap(
  ({ fit_modes }) => fit_modes,
);

const mode = (id: string): Schema<"FitModeResponse"> => {
  const found = modes.find((candidate) => candidate.id === id);

  if (found === undefined) {
    throw new Error(id);
  }

  return found;
};

const STATE = {
  data: {},
  interpolation: {
    enabled: false,
    loading: false,
    values: {},
    failed: [],
    failure: null,
  },
  energy: { unit: "K", per_kelvin: 1 },
};

const answer = (
  curves: Record<string, (number | null)[]>,
  measuredPoints: Schema<"CalcResponse">["measured_points"] = {},
): Schema<"CalcResponse"> => ({
  temperature_k: [100, 200],
  curves,
  known_issues: [],
  rmse: {},
  measured_points: measuredPoints,
});

const SWEEP: Schema<"DopingSweepResponse"> = {
  temperature_k: 300,
  core_version: "test",
  curves: {
    fermi_energy_k: [-400, -200, 0],
    seebeck_v_per_k: [3e-4, 2e-4, 1e-4],
    electrical_conductivity_s_per_m: [1e3, 1e4, 1e5],
    hall_concentration_per_cm3: [1e18, null, 1e20],
  },
  spb: {
    spb_seebeck_v_per_k: [4e-4, 2e-4, 1e-4, 5e-5],
    spb_hall_concentration_per_cm3: [1e16, 1e19, 1e20, 1e22],
    spb_electrical_conductivity_s_per_m: [1e1, 1e4, 1e5, 1e7],
  },
  spb_band: 2,
  point: {
    seebeck_v_per_k: 1.5e-4,
    electrical_conductivity_s_per_m: 3e4,
    hall_concentration_per_cm3: 3e19,
  },
};

// ρ loaded on the grid of the points, which they are drawn on.
const WITH_RHO = {
  ...STATE,
  data: {
    resistivity: {
      measurement: { temperature_k: [100, 200], values: [1e-5, 2e-5] },
    } as unknown as SessionData,
  },
};

describe("power factor", () => {
  test("draws the model and the points of S²/ρ in µW/(cm·K²)", () => {
    const view = chartTabView(
      "power_factor",
      mode("dpb_s_rho"),
      WITH_RHO,
      answer(
        {},
        {
          power_factor_w_per_m_k2: {
            temperature_k: [100, 200],
            values: [1e-3, 2e-3],
          },
        },
      ),
      answer({ power_factor_w_per_m_k2: [1e-3, 1.5e-3] }),
    );
    expect(view.empty).toBeNull();
    expect(view.curves[0]?.values).toEqual([10, 15]);
    expect(view.measurements?.values).toEqual([10, 20]);
    // Points on another grid than the loaded ρ are an old answer, and are not drawn.
    expect(
      chartTabView(
        "power_factor",
        mode("dpb_s_rho"),
        STATE,
        answer(
          {},
          {
            power_factor_w_per_m_k2: { temperature_k: [100], values: [1e-3] },
          },
        ),
        null,
      ).measurements,
    ).toBeNull();
  });

  test("says so, only then, when S is interpolated onto the ρ temperatures", () => {
    const points = answer(
      {},
      {
        power_factor_w_per_m_k2: {
          temperature_k: [100, 200],
          values: [1e-3, 2e-3],
        },
      },
    );
    const withS = (temperatureK: number[]) => ({
      ...WITH_RHO,
      data: {
        ...WITH_RHO.data,
        seebeck: {
          measurement: { temperature_k: temperatureK, values: [1e-4, 1e-4] },
        } as unknown as SessionData,
      },
    });
    const sameGrid = chartTabView(
      "power_factor",
      mode("dpb_s_rho"),
      withS([100, 200]),
      points,
      answer({ power_factor_w_per_m_k2: [1e-3, 1.5e-3] }),
    );
    expect(sameGrid.note).toBeNull();
    const otherGrid = chartTabView(
      "power_factor",
      mode("dpb_s_rho"),
      withS([90, 210]),
      points,
      answer({ power_factor_w_per_m_k2: [1e-3, 1.5e-3] }),
    );
    expect(otherGrid.note).toContain("interpolated onto the ρ temperatures");
  });

  test("needs ρ: not in an S-only mode", () => {
    const view = chartTabView("power_factor", mode("dpb_s"), STATE, null, null);
    expect(view.empty).not.toBeNull();
  });
});

describe("mobilities", () => {
  test("Hall mobility needs R_H in the mode", () => {
    expect(
      chartTabView("hall_mobility", mode("dpb_s_rho"), STATE, null, null).empty,
    ).not.toBeNull();
    expect(
      chartTabView("hall_mobility", mode("dpb_s_rho_rh"), STATE, null, null)
        .empty,
    ).toBeNull();
  });

  test("are drawn for acPh, dis and acPhDis only", () => {
    for (const tab of ["hall_mobility", "weighted_mobility"] as const) {
      const ionized = chartTabView(
        tab,
        mode("spb_s_rho_rh"),
        { ...STATE, scattering: "ionized" },
        null,
        answer({}),
      );
      expect(ionized.empty, tab).not.toBeNull();
      const phonons = chartTabView(
        tab,
        mode("spb_s_rho_rh"),
        { ...STATE, scattering: "acPh" },
        null,
        answer({}),
      );
      expect(phonons.empty, tab).toBeNull();
    }
  });

  test("μ_w of a legacy DPB, with no band types, says what it needs", () => {
    expect(
      chartTabView("weighted_mobility", mode("dpb_s_rho"), STATE, null, null)
        .empty?.title,
    ).toBe("DPB with band types only");
  });

  test("μ_w is a dashed curve per band, with Snyder's estimate as a gray reference", () => {
    const view = chartTabView(
      "weighted_mobility",
      mode("spb_s_rho"),
      { ...STATE, scattering: "acPh" },
      null,
      answer({
        weighted_mobility_band_1_cm2_per_v_s: [300, 100],
        weighted_mobility_snyder_cm2_per_v_s: [250, 90],
      }),
    );
    expect(view.yAxisLog).toBe(true);
    expect(view.curves.map(({ dashed }) => dashed)).toEqual([true]);
    expect(view.referenceLines).toHaveLength(1);
    expect(view.referenceLines[0]?.curve?.values).toEqual([250, 90]);
  });
});

describe("Pisarenko and Jonker", () => {
  test("S against n_H or σ, on a log x axis, with the point of the data", () => {
    const pisarenko = chartTabView(
      "pisarenko",
      mode("dpb_s_rho_rh"),
      // A field already at another temperature: the labels follow the answer's.
      { ...STATE, sweepTemperatureK: 500 },
      null,
      null,
      null,
      SWEEP,
    );
    expect(pisarenko.xAxis?.log).toBe(true);
    expect(pisarenko.measurements?.label).toBe("Data at 300 K");
    expect(pisarenko.referenceLines[0]?.label).toBe("SPB, DOS mass of band 2");
    // A doping where R_H has the other sign has no n_H, and is left out.
    expect(pisarenko.curves[0]?.temperatureK).toEqual([1e18, 1e20]);
    expect(pisarenko.curves[0]?.values).toEqual([300, 100]);
    expect(pisarenko.measurements?.temperatureK).toEqual([3e19]);
    expect(pisarenko.measurements?.values[0]).toBeCloseTo(150, 9);
    // The SPB comparison only within the model's span, so it does not stretch the axis.
    expect(pisarenko.referenceLines[0]?.curve?.temperatureK).toEqual([
      1e19, 1e20,
    ]);
    const jonker = chartTabView(
      "jonker",
      mode("dpb_s_rho"),
      STATE,
      null,
      null,
      null,
      SWEEP,
    );
    expect(jonker.curves[0]?.temperatureK).toEqual([1e3, 1e4, 1e5]);
    expect(jonker.measurements?.temperatureK).toEqual([3e4]);
  });

  const lowDoped = (
    pointPerCm3: number,
    density = [1e11, 1e14, 1e16, 1e18],
  ): Schema<"DopingSweepResponse"> => ({
    ...SWEEP,
    curves: {
      seebeck_v_per_k: [1.7e-3, 1.2e-3, 8e-4, 3e-4],
      electrical_conductivity_s_per_m: [1e-3, 1, 1e2, 1e4],
      hall_concentration_per_cm3: density,
    },
    spb: {
      spb_seebeck_v_per_k: [6e-4, 4e-4],
      spb_hall_concentration_per_cm3: [1e12, 1e17],
    },
    point: {
      seebeck_v_per_k: 1.5e-4,
      electrical_conductivity_s_per_m: 3e4,
      hall_concentration_per_cm3: pointPerCm3,
    },
  });
  const viewOf = (
    tab: "pisarenko" | "jonker",
    sweep: Schema<"DopingSweepResponse">,
  ) => chartTabView(tab, mode("dpb_s_rho_rh"), STATE, null, null, null, sweep);

  test("the Pisarenko axes leave out n_H below 10¹⁵ cm⁻³, the curve and its CSV do not", () => {
    const view = viewOf("pisarenko", lowDoped(1e17));
    expect(view.xAxis?.span?.[0]).toBe(1e15);
    expect(view.yLimit?.min).toBeCloseTo(300, 9);
    // Halfway in decades from 1200 µV/K at 10¹⁴ to 800 at 10¹⁶, where the drawn line is cut.
    expect(view.yLimit?.max).toBeCloseTo(1000, 9);
    expect(view.curves[0]?.temperatureK).toEqual([1e11, 1e14, 1e16, 1e18]);
    expect(chartCsv(view, "n_H, cm⁻³")).toContain(
      '"Model, doping varied",100000000000,1700',
    );
  });

  test("a data point below 10¹⁵ cm⁻³ is still in view, with the model around it", () => {
    const view = viewOf("pisarenko", lowDoped(5e13));
    expect(view.xAxis?.span?.[0]).toBeCloseTo(5e13 / 1.5, -6);
    // From 1700 µV/K at 10¹¹ to 1200 at 10¹⁴, cut just below the data point's n_H.
    const share = Math.log10(5e13 / 1.5 / 1e11) / 3;
    expect(view.yLimit?.max).toBeCloseTo(1700 - 500 * share, 9);
  });

  test("a model wholly below 10¹⁵ cm⁻³ is drawn whole, as is every Jonker curve", () => {
    const low = viewOf("pisarenko", lowDoped(1e17, [1e11, 1e12, 1e13, 1e14]));
    expect(low.xAxis?.span?.[0]).toBeCloseTo(1e11 / 1.5, -3);
    const jonker = viewOf("jonker", lowDoped(1e17));
    expect(jonker.xAxis?.span?.[0]).toBeCloseTo(1e-3 / 1.5, 9);
    expect(jonker.yLimit).toEqual(viewOf("jonker", SWEEP).yLimit);
  });

  test("Pisarenko needs R_H and Jonker ρ", () => {
    expect(
      chartTabView("pisarenko", mode("dpb_s_rho"), STATE, null, null).empty,
    ).not.toBeNull();
    expect(
      chartTabView("jonker", mode("dpb_s"), STATE, null, null).empty,
    ).not.toBeNull();
    expect(SWEEP_TABS).toEqual(["pisarenko", "jonker"]);
  });
});

describe("the data of a chart as CSV", () => {
  test("a row per point of each series, with the axis titles as columns", () => {
    const view = chartTabView(
      "pisarenko",
      mode("dpb_s_rho_rh"),
      STATE,
      null,
      null,
      null,
      SWEEP,
    );
    const lines = chartCsv(view, "n_H, cm⁻³").trimEnd().split("\n");
    expect(lines[0]).toMatch(
      /^# Chart of S against the Hall density nH at 300 K/,
    );
    expect(lines[1]).toBe('Series,"nH, cm⁻³","S, µV/K"');
    expect(lines).toContain('"Model, doping varied",1000000000000000000,300');
    expect(lines).toContain(
      '"SPB, DOS mass of band 2",10000000000000000000,200',
    );
    expect(lines.at(-1)).toMatch(/^Data at 300 K,30000000000000000000,150/);
    // The comment, the header, two model points, two SPB points and the data point.
    expect(lines).toHaveLength(7);
  });
});

test("a sweep at another temperature is another answer", async () => {
  const { dopingSweepScope } = await import("./live-curves");
  const request = {
    model: "spb",
    fit_mode: "spb_s_rho",
    scattering: "acPh",
    parameters: { band_mass: 1, fermi_energy: 100 },
    temperature_k: 300,
  };
  expect(dopingSweepScope(request)).not.toBe(
    dopingSweepScope({ ...request, temperature_k: 500 }),
  );
});

describe("what the charts say about their own reach", () => {
  test("Snyder's model curve is cut where it falls far below the rest, and labelled there", () => {
    const view = chartTabView(
      "weighted_mobility",
      mode("spb_s_rho"),
      { ...STATE, scattering: "acPh" },
      null,
      answer({
        weighted_mobility_band_1_cm2_per_v_s: [300, 100],
        weighted_mobility_snyder_cm2_per_v_s: [250, 1],
      }),
    );
    expect(view.referenceLines[0]?.curve?.values).toEqual([250, null]);
    expect(view.referenceLines[0]?.value).toBe(250);
  });

  test("a sweep outside the fit range, or past the data, says so", () => {
    const outside = chartTabView(
      "jonker",
      mode("dpb_s_rho"),
      { ...WITH_RHO, fitRange: { minK: 50, maxK: 250 } },
      null,
      null,
      null,
      { ...SWEEP, point: null },
    );
    expect(outside.note).toContain("outside the fit range");
    expect(outside.note).toContain("do not reach 300 K");
    // The SPB curve is named in the legend, with no label on the chart.
    expect(outside.referenceLines[0]?.inLegend).toBe(true);
  });

  test("a sweep within the fit range and the data has no note", () => {
    const inside = chartTabView(
      "jonker",
      mode("dpb_s_rho"),
      { ...WITH_RHO, fitRange: { minK: 50, maxK: 800 } },
      null,
      null,
      null,
      SWEEP,
    );
    expect(inside.note).toBeNull();
  });
});
