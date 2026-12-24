// @vitest-environment node

import { describe, expect, test } from "vitest";

import { MODELS } from "@e2e/support/models";
import { chartTabView } from "@entities/session";
import type { Schema } from "@shared/api";

import { chartCsv } from "./chart-data";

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
