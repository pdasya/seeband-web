import { readFileSync } from "node:fs";

import type { Page } from "@playwright/test";

import type { Schema } from "@shared/api";

import { packageFile } from "./paths";

const contract = JSON.parse(
  readFileSync(packageFile("@seeband/api-client/openapi.json"), "utf8"),
) as {
  paths: {
    "/api/demo": {
      get: {
        responses: {
          "200": {
            content: {
              "application/json": {
                examples: Record<string, { value: unknown }>;
              };
            };
          };
        };
      };
    };
    "/api/models": {
      get: {
        responses: {
          "200": {
            content: {
              "application/json": {
                examples: Record<string, { value: unknown }>;
              };
            };
          };
        };
      };
    };
  };
};

/** The real descriptions with E_F, as the contract's example holds them. */
export const FERMI_ENERGY_MODELS = Object.values(
  contract.paths["/api/models"].get.responses["200"].content["application/json"]
    .examples,
)[0]?.value as { models: object[] };

/**
 * With the level named μ at 300 K, as the app asks for it. Its numbers stay those of E_F, and DPB
 * the signed-mass one: the tests need the names, and the API tests check the numbers.
 */
const withPotential = (models: { models: object[] }): { models: object[] } =>
  JSON.parse(
    JSON.stringify(models).replaceAll('"fermi_energy"', '"mu_300_k"'),
  ) as { models: object[] };

export const MODELS = withPotential(FERMI_ENERGY_MODELS);

/** With DPB as the app gets it from a server: a positive mass ratio and a signed offset. */
export const EXPLICIT_MODELS = JSON.parse(
  JSON.stringify(MODELS)
    .replaceAll('"m_eff"', '"mass_ratio"')
    .replaceAll('"band_gap"', '"band_offset_k"'),
) as { models: object[] };

/** Three bands, which `parameterization=band_composition_v1` lists, as the contract's example holds them. */
export const THREE_BAND_MODELS = withPotential(
  contract.paths["/api/models"].get.responses["200"].content["application/json"]
    .examples.band_composition?.value as { models: object[] },
);

/** Synthetic S-only warning for generic UI scope tests, independent of fixed physics issues. */
export const SYNTHETIC_SEEBECK_ISSUE = {
  id: "synthetic_seebeck_issue",
  severity: "unreliable",
  message_key: "test.synthetic_seebeck_issue",
  fixed_by: "test fixture",
  scattering: ["ionized"],
  curve_kinds: ["measured", "seebeck"],
  columns: ["seebeck_v_per_k"],
  affects_fit: true,
} satisfies Schema<"ModelResponse">["fit_modes"][number]["known_issues"][number];

export const MODELS_WITH_SEEBECK_ISSUE = {
  ...MODELS,
  models: (MODELS.models as Schema<"ModelResponse">[]).map((model) => ({
    ...model,
    fit_modes: model.fit_modes.map((mode) => ({
      ...mode,
      known_issues: [
        ...mode.known_issues,
        ...(["dpb_s_rho", "dpb_s_rho_rh"].includes(mode.id)
          ? [SYNTHETIC_SEEBECK_ISSUE]
          : []),
      ],
    })),
  })),
};

/** The demo, as the contract's example holds it. */
export const DEMO = Object.values(
  contract.paths["/api/demo"].get.responses["200"].content["application/json"]
    .examples,
)[0]?.value as { measurements: Record<string, { points: number }> };

/** A curve of 3 points, for tests about other things. Later routes in a test take over from it. */
export const CALC = {
  temperature_k: [100, 300, 500],
  curves: { seebeck_v_per_k: [1e-4, 2e-4, 1.5e-4] },
  known_issues: [],
  rmse: {},
};

/** A band diagram for tests about other things. */
const BAND_DIAGRAM = {
  wavevector_nm_inv: [-2, 0, 2],
  curves: {
    band_1_energy_k: [-1768.52, 0, -1768.52],
    band_2_energy_k: [2768.52, 1000, 2768.52],
    mu_300_k: [-100, -100, -100],
  },
  known_issues: [],
  reference_mass_assumed: true,
  energy_window_k: [-1200, 2100],
};

/** Leaves the values as they are, for tests about other things. */
const NO_GUESS = {
  status: "no_net",
  reason: "temperature_span",
  first_temperature_k: 100,
  last_temperature_k: 200,
  available_ranges: [{ min_temperature_k: 300, max_temperature_k: 800 }],
  warnings: [],
};

/** The start estimate that keeps the start it was sent, for tests about other things. */
export const keptStart = (body: { start: Record<string, number> }) => ({
  values: body.start,
  source: "given",
  carrier_type: null,
  carrier_type_from_s: false,
  chi2: null,
  chi2_given: null,
  hall_sign_conflict: false,
});

export const serveModels = async (page: Page, models = MODELS) => {
  await page.route(/\/api\/models(?:\?.*)?$/, (route) =>
    route.fulfill({ json: models }),
  );
  await page.route("**/api/calc", (route) => route.fulfill({ json: CALC }));
  await page.route("**/api/guess", (route) =>
    route.fulfill({ json: NO_GUESS }),
  );
  await page.route("**/api/start", (route) =>
    route.fulfill({ json: keptStart(route.request().postDataJSON()) }),
  );
  // A chart shows the bands from the start.
  await page.route("**/api/band-diagram", (route) =>
    route.fulfill({ json: BAND_DIAGRAM }),
  );
};
