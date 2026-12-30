import contract from "@seeband/api-client/openapi.json";

import type { Schema } from "@shared/api";

import type { FitState } from "../model/store";
import type { EngineReport } from "./engine-summary";

const examples = contract.paths["/api/models"].get.responses["200"].content[
  "application/json"
].examples as unknown as Record<
  string,
  { value: { models: Schema<"ModelResponse">[] } }
>;
const listed = (examples.band_composition?.value.models ?? [])
  .flatMap(({ fit_modes }) => fit_modes)
  .find(({ id }) => id === "tpb_s_rho_rh") as Schema<"FitModeResponse">;
/** The example has E_F; the app asks for μ at 300 K in its place. */
export const mode: Schema<"FitModeResponse"> = {
  ...listed,
  parameters: listed.parameters.map((parameter) =>
    parameter.name === "fermi_energy"
      ? { ...parameter, name: "mu_300_k" }
      : parameter,
  ),
};

const FIXED = {
  F: 100,
  "b1.crossover_ratio": 1,
  "b2.crossover_ratio": 1,
  "b3.crossover_ratio": 1,
};
// Blind set E7 of the TPB engine test: three minima within Δχ² of each other.
const BEST = {
  mu_300_k: -1434.92,
  "b2.edge_offset_k": 4400.85,
  "b3.edge_offset_k": -1193.94,
  "b1.mass_me": 0.891613,
  "b2.mass_ratio": 1.01752,
  "b3.mass_ratio": 3.5458,
  "b2.weight": 4.84496,
  "b3.weight": 6.93708,
  A: 30956.8,
};
export const ENGINE: EngineReport = {
  error_model: "relative",
  errors: { seebeck: 0.05, resistivity: 0.05, hall: 0.1 },
  relative_floor_fraction: 0.01,
  chi2: 12.6434,
  dof: 66,
  reduced_chi2: 0.191567,
  adequacy: {
    seebeck: {
      chi2: 3.6998,
      points: 25,
      runs: 15,
      expected_runs: 13.48,
      runs_z: 0.62,
    },
    resistivity: {
      chi2: 3.494,
      points: 25,
      runs: 11,
      expected_runs: 13.48,
      runs_z: -1.02,
    },
    hall: {
      chi2: 5.4496,
      points: 25,
      runs: 14,
      expected_runs: 13.32,
      runs_z: null,
    },
  },
  seed: 1,
  budget_s: 150,
  elapsed_s: 37.0424,
  starts_requested: 9,
  starts_outside_domain: 0,
  starts_refined: 9,
  starts_not_reached: 0,
  refinements_not_reached: 0,
  best_start: "lhs[6]",
  relabelled: false,
  delta_chi2: 4,
  alternatives: [
    {
      parameters: {
        ...FIXED,
        mu_300_k: -832.415,
        "b2.edge_offset_k": 5826.24,
        "b3.edge_offset_k": -1763.31,
        "b1.mass_me": 1.81255,
        "b2.mass_ratio": 0.921675,
        "b3.mass_ratio": 1.61091,
        "b2.weight": 6.26335,
        "b3.weight": 0.527975,
        A: 66184.9,
      },
      chi2: 12.7092,
      status: "converged",
      start: "start",
    },
    {
      parameters: {
        ...FIXED,
        mu_300_k: 934.148,
        "b2.edge_offset_k": 7500.52,
        "b3.edge_offset_k": 1766.46,
        "b1.mass_me": 2.92868,
        "b2.mass_ratio": 0.537515,
        "b3.mass_ratio": 0.618901,
        "b2.weight": 10,
        "b3.weight": 1.87971,
        A: 21793.3,
      },
      chi2: 12.7097,
      status: "exact_twin",
      start: "lhs[2]",
    },
  ],
  varies_between_minima: ["mu_300_k", "b3.edge_offset_k", "b1.mass_me"],
  span_between_minima: {
    mu_300_k: [-1434.92, 934.148],
    "b3.edge_offset_k": [-1763.31, 1766.46],
    "b1.mass_me": [0.891613, 2.92868],
  },
  error_floors: { seebeck: 1e-6 },
  sigma_from: "model",
  multistart_incomplete: false,
  refinements_outside_domain: 0,
};
const notDetermined = Object.fromEntries(
  Object.keys(BEST).map((name) => [name, "not_determined" as const]),
);
export const RESULT = {
  parameters: { ...BEST, ...FIXED },
  status: "not_determined",
  algorithm: "fit-engine-v1",
  parameter_errors: {
    "b2.edge_offset_k": 15920.7,
    "b2.mass_ratio": 8.2965,
    A: 33259.5,
  },
  parameter_status: {
    ...notDetermined,
    F: "fixed",
    "b1.crossover_ratio": "fixed",
  },
  at_bounds: [],
  known_issues: [],
  held: [],
  diagnostics: { engine: ENGINE },
} as unknown as Schema<"FitResponse">;
export const done: FitState = { status: "done", result: RESULT };
