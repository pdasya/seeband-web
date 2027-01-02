import { readFileSync } from "node:fs";

import type { Page } from "@playwright/test";
import { strFromU8, unzipSync } from "fflate";

import { bands } from "./support/bands";
import { clickRun, fakeFit } from "./support/fake-fit";
import {
  CALC,
  DEMO,
  EXPLICIT_MODELS,
  MODELS_WITH_SEEBECK_ISSUE,
  serveModels,
  SYNTHETIC_SEEBECK_ISSUE,
} from "./support/models";
import { expect, test } from "./support/test";

const PARSED = (quantity: string) => ({
  headers: ["T", "x"],
  column_count: 2,
  row_count: 2,
  preview: [],
  preview_si: [],
  mapping: [],
  measurements: {
    [quantity]: {
      temperature_k: [100, 200],
      values: [1e-5, 2e-5],
      points: 2,
      min_temperature_k: 100,
      max_temperature_k: 200,
    },
  },
  errors: [],
  warnings: [],
  warnings_omitted: 0,
  interpolated: {},
  interpolation_failed: [],
  interpolation_failure_reasons: {},
});

const RESULT = {
  algorithm: "verified-sequential-v2",
  parameters: { m_eff: 0.5, band_gap: 900, mu_300_k: -50 },
  status: "converged",
  iterations: 5,
  parameter_errors: {},
  parameter_status: {
    m_eff: "estimated",
    band_gap: "estimated",
    mu_300_k: "estimated",
    A: "estimated",
    B: "estimated",
  },
  at_bounds: [],
  known_issues: [],
};

const RMSE = {
  seebeck: { value: 111, unit: "uV/K" },
  resistivity: { value: 22, unit: "%" },
};

const stub = async (page: Page) => {
  await fakeFit(page);
  await serveModels(page);
  await page.route("**/api/calc", (route) =>
    route.fulfill({ json: { ...CALC, rmse: RMSE } }),
  );
  await page.route("**/api/parse", (route) => {
    const { expected } = route.request().postDataJSON() as {
      expected: string;
    };

    return route.fulfill({ json: PARSED(expected) });
  });
};

/** DPB S + ρ with its data, the design's first state. */
const openFit = async (
  page: Page,
  // After the stubs, as a later route takes over from them.
  more: (page: Page) => Promise<unknown> = async () => {},
) => {
  await stub(page);
  await more(page);
  await page.goto("/fit");
  await expect(page.getByRole("slider", { name: "μ" })).toBeVisible();
  for (const filled of [0, 1]) {
    await page
      .locator('input[type="file"]')
      .first()
      .setInputFiles({
        name: `f${String(filled)}.txt`,
        mimeType: "text/plain",
        buffer: Buffer.from("T x\n100 1\n"),
      });
    await expect(page.getByText(/^2 points/)).toHaveCount(filled + 1);
  }
  await expect(page.getByRole("button", { name: "Run fit" })).toBeEnabled();
};

const send = (page: Page, event: object) =>
  page.evaluate((value) => {
    window.fitTest.send(value);
  }, event);

const finishWith = async (page: Page, result: object = {}) => {
  await clickRun(page);
  await send(page, { type: "started" });
  await send(page, { type: "done", result: { ...RESULT, ...result } });
  await expect(page.getByRole("button", { name: "Run fit" })).toBeVisible();
};

// Inside the app, as a reload would start a new session. It waits for the page, as the fit
// screen has its own Data to file, which a test must not open on the way.
const toResults = async (page: Page) => {
  await page.getByRole("link", { name: "Results", exact: true }).click();
  await expect(page).toHaveURL(/\/results$/);
  await expect(
    page.getByRole("heading", { level: 1, name: "Results", exact: true }),
  ).toBeVisible();
};

const table = (page: Page) =>
  page.getByRole("table", { name: "Fit parameters" });
// The last cell of a row, which says how the fit found the parameter.
const statusOf = (page: Page, symbol: string) =>
  row(page, symbol).getByRole("cell").last();
// By its first cell: the symbol, then what it is.
const row = (page: Page, symbol: string) =>
  table(page)
    .getByRole("row")
    .filter({
      has: page.getByRole("cell", {
        name: new RegExp(
          `^${symbol.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}[ ,]`,
        ),
      }),
    });
const kpi = (page: Page, label: string) =>
  page.locator("dl > div").filter({ hasText: label });

test("with no fit, it says so and leads to the fit", async ({ page }) => {
  await stub(page);
  await page.goto("/results");

  await expect(
    page.getByText(
      "No fit for the current values. Run one on the model fit page.",
    ),
  ).toBeVisible();
  await expect(table(page)).toHaveCount(0);
  // No empty line under the title.
  await expect(page.locator("main p:empty")).toHaveCount(0);
  await page.getByRole("link", { name: "Run a fit" }).click();
  await expect(page).toHaveURL(/\/fit$/);
});

test("a fit sums up: status, KPIs and each parameter with its status", async ({
  page,
}) => {
  await openFit(page);
  await finishWith(page);
  await toResults(page);

  await expect(
    page
      .locator('[data-slot="badge"]')
      .filter({ hasText: /^Numerically settled/ }),
  ).toHaveText("Numerically settled");
  await expect(
    page.getByText("DPB · Acoustic phonons · S + ρ · range 50–800 K", {
      exact: true,
    }),
  ).toBeVisible();

  await expect(kpi(page, "Model")).toContainText("DPB");
  await expect(kpi(page, "Model")).toContainText("Double parabolic band");
  await expect(kpi(page, "Scattering")).toContainText("Acoustic phonons");
  await expect(kpi(page, "RMSE S")).toContainText("111 µV/K");
  await expect(kpi(page, "RMSE ρ")).toContainText("22 %");
  await expect(kpi(page, "RMSE RH")).toHaveCount(0);
  await expect(kpi(page, "Iterations")).toContainText("5");
  await expect(kpi(page, "Iterations")).toContainText("limit 1000");

  await expect(row(page, "m₂/m₁")).toContainText("Mass ratio of the bands");
  await row(page, "m₂/m₁").getByRole("button").hover();
  await expect(page.getByRole("tooltip")).toContainText(
    "single-valley mass ratio",
  );
  await expect(row(page, "m₂/m₁")).toContainText("0,5");
  await expect(row(page, "m₂/m₁")).toContainText("estimated");
  await expect(row(page, "Eg")).toContainText("0,07756");
  // What no fit finds goes under the table.
  await expect(row(page, "N₁, N₂")).toHaveCount(0);
  await expect(page.getByText("N₁, N₂ = 1, 1")).toBeVisible();
  await expect(row(page, "m₁")).toContainText("needs RH");

  // The design's stand-ins are gone.
  await expect(page.getByText("[N]")).toHaveCount(0);
  await expect(page.getByText(/synthetic/i)).toHaveCount(0);
});

// The shared fit engine's report: χ²/dof, an error or a span per value, and other minima.
const ENGINE = {
  error_model: "relative",
  errors: { seebeck: 0.05, resistivity: 0.05 },
  relative_floor_fraction: 0.01,
  chi2: 12.64,
  dof: 45,
  reduced_chi2: 0.281,
  curve_chi2: {
    chi2: 21.6,
    reduced_chi2: 0.48,
    by_quantity: { seebeck: 8.4, resistivity: 13.2 },
  },
  adequacy: {
    seebeck: {
      chi2: 7.1,
      points: 25,
      runs: 13,
      expected_runs: 13.5,
      runs_z: -0.2,
    },
    resistivity: {
      chi2: 5.5,
      points: 25,
      runs: 11,
      expected_runs: 13.5,
      runs_z: null,
    },
  },
  seed: 1,
  budget_s: 150,
  elapsed_s: 37.04,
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
        m_eff: 0.9,
        band_gap: 900,
        mu_300_k: 120,
        A: 3e4,
        B: 2e4,
      },
      chi2: 12.71,
      status: "converged",
      start: "start",
    },
    {
      parameters: {
        m_eff: 0.51,
        band_gap: 903,
        mu_300_k: -48,
        A: 3.1e4,
        B: 2e4,
      },
      chi2: 12.76,
      status: "not_refined",
      start: "lhs[2]",
    },
  ],
  varies_between_minima: ["m_eff", "mu_300_k"],
  span_between_minima: { m_eff: [0.5, 0.9], mu_300_k: [-50, 120] },
  error_floors: { seebeck: 1e-6 },
  sigma_from: "model",
  multistart_incomplete: false,
  refinements_outside_domain: 0,
};
const ENGINE_RESULT = {
  algorithm: "fit-engine-v1",
  status: "not_determined",
  parameters: { m_eff: 0.5, band_gap: 900, mu_300_k: -50, A: 3e4, B: 2e4 },
  parameter_errors: { band_gap: 12.5, A: 1500 },
  parameter_status: {
    m_eff: "not_determined",
    band_gap: "weakly_identified",
    mu_300_k: "not_determined",
    A: "weakly_identified",
    B: "not_determined",
  },
  diagnostics: {
    termination: "converged",
    stage_consistent: true,
    objectives: {},
    optimality: {},
    evaluations: 812,
    recoveries: 0,
    residuals: {},
    unidentified: [],
    engine: ENGINE,
  },
};

test("an engine fit shows χ²/dof, an error or span per value, and the other solutions", async ({
  page,
}) => {
  await openFit(page);
  await finishWith(page, ENGINE_RESULT);
  await toResults(page);

  await expect(kpi(page, "χ²/dof")).toContainText("0,48");
  await expect(kpi(page, "χ²/dof")).toContainText(
    "χ² 21,6 on 45 degrees of freedom",
  );
  await expect(page.getByText("S 8,4/25 · ρ 13,2/25")).toBeVisible();
  await expect(row(page, "Eg")).toContainText("± 0,0011");
  await expect(row(page, "m₂/m₁")).toContainText("+ 0,4");
  await expect(
    page.getByText(/^For m₂\/m₁.*: how far the solutions found differ\./),
  ).toBeVisible();
  await expect(page.getByText(/^± is one local standard error/)).toHaveCount(0);
  await expect(page.getByText("not described")).toHaveCount(0);

  const solutions = page.getByRole("table", {
    name: "The best solution and the others",
  });
  await expect(solutions.getByRole("columnheader")).toHaveCount(4);
  await expect(solutions).toContainText("not refined · start 3 of 8");
  await expect(solutions).toContainText("Δχ² 0");
  await expect(solutions.locator("tr[data-varies]")).toHaveCount(2);
  await expect(
    page.getByText("2 other solutions are within Δχ² of the best.", {
      exact: false,
    }),
  ).toBeVisible();
  await expect(
    page.getByText("9 of 9 starts refined", { exact: false }),
  ).toBeVisible();

  if (process.env.ENGINE_SCREENSHOT !== undefined) {
    await page.screenshot({
      path: process.env.ENGINE_SCREENSHOT,
      fullPage: true,
    });
  }
});

test("a fit of another method has no engine summary", async ({ page }) => {
  await openFit(page);
  await finishWith(page);
  await toResults(page);
  await expect(kpi(page, "χ²/dof")).toHaveCount(0);
  await expect(
    page.getByRole("heading", { name: "Other solutions" }),
  ).toHaveCount(0);
  await expect(
    page.getByText(/^The uncertainty of the values is not assessed/),
  ).toBeVisible();
});

test("a fit under way, or one that gave no values, has no summary", async ({
  page,
}) => {
  await openFit(page);
  await clickRun(page);
  await send(page, { type: "started" });
  await toResults(page);
  await expect(page.getByText(/^A fit is running/)).toBeVisible();

  await send(page, {
    type: "done",
    result: { ...RESULT, status: "failed", message: "x" },
  });
  await expect(page.getByText(/^The last fit gave no values/)).toBeVisible();
  await expect(table(page)).toHaveCount(0);
});

test("a failed Results curve explains the admissible Fermi energy", async ({
  page,
}) => {
  await openFit(page);
  await finishWith(page);
  await page.route("**/api/calc", (route) =>
    route.fulfill({
      status: 422,
      json: {
        code: "calculation_failed",
        message: "x",
        details: [
          {
            code: "chemical_potential_dpb_fermi_energy",
            message: "x",
            location: ["body", "parameters"],
          },
        ],
      },
    }),
  );
  await toResults(page);

  await expect(
    page
      .getByRole("region", { name: "Additional graphs" })
      .getByRole("alert")
      .filter({ hasText: "neither valence band has hole carriers" })
      .first(),
  ).toBeVisible();
});

test("demo data say so on the results", async ({ page }) => {
  await stub(page);
  await page.route("**/api/demo", (route) => route.fulfill({ json: DEMO }));
  await page.goto("/fit?demo=1");
  await expect(
    page.getByRole("button", { name: "Clear demo data" }),
  ).toBeVisible();
  await finishWith(page);
  await toResults(page);

  await expect(page.getByText(/^Demo data · DPB/)).toBeVisible();
  await expect(page.getByText(/^Synthetic data, generated with/)).toBeVisible();
});

test("an RMSE that is on its way or failed says so, not that data are missing", async ({
  page,
}) => {
  await openFit(page);
  await finishWith(page);
  // Every request waits until the answer is set, as the fit screen may still have one on its way,
  // and any later one gets the same answer.
  const pending: ((ok: boolean) => void)[] = [];
  const set: { ok?: boolean } = {};
  await page.unroute("**/api/calc");
  await page.route("**/api/calc", async (route) => {
    const ok =
      set.ok ??
      (await new Promise<boolean>((resolve) => {
        pending.push(resolve);
      }));
    await (ok
      ? route.fulfill({ json: { ...CALC, rmse: RMSE } })
      : route.fulfill({ status: 500, json: { code: "internal_error" } }));
  });
  await toResults(page);

  await expect(kpi(page, "RMSE S")).toContainText("calculating…");
  await expect(kpi(page, "RMSE S")).not.toContainText("needs measurements");
  await expect.poll(() => pending.length).toBeGreaterThan(0);
  set.ok = false;
  for (const answer of pending) {
    answer(false);
  }

  await expect(kpi(page, "RMSE S")).toContainText("could not be calculated");
  await expect(
    page.getByText("The RMSE could not be calculated for the current values."),
  ).toBeVisible();
});

test("a change after the fit leaves no summary, for values it did not fit", async ({
  page,
}) => {
  await openFit(page);
  await finishWith(page);
  await page.getByRole("slider", { name: "Eg" }).press("ArrowRight");
  await toResults(page);

  await expect(
    page.getByText(
      "No fit for the current values. Run one on the model fit page.",
    ),
  ).toBeVisible();
  await expect(table(page)).toHaveCount(0);
});

test("while the models load or fail, it says that, not that a fit gave nothing", async ({
  page,
}) => {
  await page.route(/\/api\/models(?:\?.*)?$/, (route) =>
    route.fulfill({ status: 500, json: { code: "internal_error" } }),
  );
  await page.goto("/results");

  await expect(page.getByText(/^The models could not be loaded/)).toBeVisible();
  await expect(page.getByText(/gave no values/)).toHaveCount(0);
});

test("each parameter shows how the fit found it, and none in green", async ({
  page,
}) => {
  await openFit(page);
  await finishWith(page, {
    at_bounds: ["B"],
    parameter_status: {
      m_eff: "did_not_move",
      band_gap: "estimated",
      mu_300_k: "not_determined",
      A: "not_assessed",
      B: "at_bound",
    },
  });
  await toResults(page);

  await expect(statusOf(page, "m₂/m₁")).toHaveText("did not move");
  await expect(statusOf(page, "Eg")).toHaveText("estimated");
  await expect(statusOf(page, "μ")).toHaveText("not determined");
  await expect(statusOf(page, "A")).toHaveText("not assessed");
  await expect(statusOf(page, "B")).toHaveText("at bound");
  const badges = table(page).locator('[data-slot="badge"]');
  for (const badge of await badges.all()) {
    await expect(badge).not.toHaveAttribute("data-variant", "success");
  }
  await expect(
    page.getByText(/The uncertainty of the values is not assessed\./),
  ).toBeVisible();
  // Not "Converged", and not in green.
  const status = page
    .locator('[data-slot="badge"]')
    .filter({ hasText: /^Numerically settled/ });
  await expect(status).toHaveText("Numerically settled");
  await expect(status).not.toHaveAttribute("data-variant", "success");
});

test("a settled fit that misses a curve says so beside its status, on both pages", async ({
  page,
}) => {
  await openFit(page);
  await finishWith(page, {
    ...ENGINE_RESULT,
    status: "converged",
    diagnostics: {
      ...ENGINE_RESULT.diagnostics,
      engine: {
        ...ENGINE,
        curve_chi2: null,
        adequacy: {
          ...ENGINE.adequacy,
          resistivity: { ...ENGINE.adequacy.resistivity, chi2: 400 },
        },
      },
    },
  });
  const badge = page
    .locator('[data-slot="badge"]')
    .filter({ hasText: "not described" });
  await expect(badge).toHaveText("ρ not described");
  await expect(
    page.getByRole("status").filter({ hasText: "ρ not described" }),
  ).toContainText("Numerically settled");
  await toResults(page);
  await expect(badge).toHaveText("ρ not described");
  await expect(badge).toHaveAttribute("data-variant", "warning");
  await expect(
    page.getByText("Numerically settled", { exact: true }).first(),
  ).toBeVisible();
});

test("the parameter table fits a phone, with units and statuses", async ({
  page,
}) => {
  await openFit(page);
  await finishWith(page, {
    ...ENGINE_RESULT,
    diagnostics: {
      ...ENGINE_RESULT.diagnostics,
      engine: {
        ...ENGINE,
        // Open at both ends, the longest text of the column.
        profiles: {
          band_gap: {
            lower: -1740,
            upper: 1900,
            lower_limit: "bound",
            upper_limit: "bound",
            threshold: 4,
            points: [],
            lower_chi2: null,
          },
        },
      },
    },
  });
  await toResults(page);
  await page.setViewportSize({ width: 390, height: 844 });

  await expect(row(page, "Eg")).toContainText("weakly determined");
  await expect(row(page, "Eg")).toContainText(", eV");
  await expect(row(page, "Eg")).toContainText("−0,15 to 0,16 or wider");
  const wider = await table(page).evaluate(
    (shown) => shown.scrollWidth - (shown.parentElement?.clientWidth ?? 0),
  );
  expect(wider).toBeLessThanOrEqual(0);
});

test("the fit screen shows the warnings beside the values, as the results do", async ({
  page,
}) => {
  await openFit(page);
  await finishWith(page, {
    parameter_status: {
      ...RESULT.parameter_status,
      mu_300_k: "not_determined",
    },
  });

  const panel = page.getByRole("table", { name: "Parameters in use" });
  await expect(
    panel.getByRole("row", { name: /μ/ }).getByText("not determined"),
  ).toBeVisible();
  // An estimated value gets no badge there, as the panel is narrow.
  await expect(panel.getByText("estimated")).toHaveCount(0);
  await expect(
    page.getByText(/The uncertainty of the values is not assessed\./),
  ).toBeVisible();
});

test("a fit stopped here assesses nothing, and a held value says so", async ({
  page,
}) => {
  await openFit(page);
  await clickRun(page);
  await send(page, { type: "started" });
  await send(page, {
    type: "iteration",
    iteration: 1,
    parameters: RESULT.parameters,
  });
  await page.getByRole("button", { name: "Stop" }).click();
  await toResults(page);

  await expect(statusOf(page, "m₂/m₁")).toHaveText("not assessed");
  await expect(statusOf(page, "Eg")).toHaveText("not assessed");
});

test("two fits with other scattering compare side by side after a value changed", async ({
  page,
}) => {
  await openFit(page, serveCurves);
  await finishWith(page, {
    core_version: "0.3.0",
    parameters: { m_eff: 0.5, band_gap: 900, mu_300_k: -50, A: 4e4, B: 1 },
  });
  await page.getByRole("combobox", { name: "Scattering" }).click();
  await page
    .getByRole("option", { name: "Alloy disorder", exact: true })
    .click();
  await finishWith(page, {
    core_version: "0.3.1",
    parameters: { m_eff: 0.7, band_gap: 800, mu_300_k: -40, F: 3e4, G: 1 },
  });
  // A value changed: the current result ends, and the runs stay.
  await page.getByRole("textbox", { name: "μ", exact: true }).fill("-0,001");
  await page.getByRole("textbox", { name: "μ", exact: true }).press("Enter");
  await toResults(page);

  // The page names no result for the values now in use, and the runs apart from it.
  await expect(
    page.getByText(
      "No fit for the current values. Run one on the model fit page.",
    ),
  ).toBeVisible();
  const runs = page.getByRole("table", { name: "Runs compared" });
  await expect(runs).toBeVisible();
  await expect(
    page.getByText(
      /Only a run marked as the current result is the result of the values now on the fit screen/,
    ),
  ).toBeVisible();
  const cells = (label: string) =>
    runs.getByRole("row").filter({
      has: page.getByRole("cell", { name: label, exact: true }),
    });
  await expect(cells("Scattering")).toContainText("Acoustic phonons");
  await expect(cells("Scattering")).toContainText("Alloy disorder");
  await expect(cells("Core version").getByRole("cell")).toHaveText([
    "Core version",
    "0.3.0",
    "0.3.1",
  ]);
  await expect(cells("m₂/m₁")).toContainText("0,5");
  await expect(cells("m₂/m₁")).toContainText("0,7");
  await expect(cells("RMSE S")).toContainText("111 µV/K");
  // A parameter of one scattering only is shown for that run alone.
  await expect(cells("F")).toContainText("–");
});

test("the run on screen is marked as the current result, and runs read in words", async ({
  page,
}) => {
  await openFit(page, serveCurves);
  await finishWith(page);
  await page.getByRole("combobox", { name: "Scattering" }).click();
  await page
    .getByRole("option", { name: "Alloy disorder", exact: true })
    .click();
  await finishWith(page);
  await toResults(page);

  const runs = page.getByRole("table", { name: "Runs compared" });
  // Run B, the last, is the result now on screen; run A is not.
  await expect(runs.getByRole("columnheader").nth(2)).toContainText(
    "current result",
  );
  await expect(runs.getByRole("columnheader").nth(1)).not.toContainText(
    "current result",
  );
  await expect(runs.getByRole("columnheader").first()).toHaveText("Property");
  const status = runs.getByRole("row").filter({
    has: page.getByRole("cell", { name: "Status", exact: true }),
  });
  await expect(status).toContainText("Numerically settled");
  await expect(status).not.toContainText("converged");
  // Not on paper: the report is of the current result.
  await page.emulateMedia({ media: "print" });
  await expect(runs).toBeHidden();
});

test("runs fit to another range say that their points differ", async ({
  page,
}) => {
  await openFit(page, serveCurves);
  await finishWith(page);
  // The data have points at 100 and 200 K, so a range from 150 K leaves one out.
  await page.getByLabel("T min, K").fill("150");
  await page.getByLabel("T min, K").blur();
  await finishWith(page);
  await toResults(page);

  await expect(
    page.getByText(/^These runs were fit to different points/),
  ).toBeVisible();
  const range = page
    .getByRole("table", { name: "Runs compared" })
    .getByRole("row")
    .filter({
      has: page.getByRole("cell", { name: "Fit range", exact: true }),
    });
  await expect(range).toContainText("50–800 K");
  await expect(range).toContainText("150–800 K");
});

const logSteps = (page: Page) =>
  page.getByRole("list", { name: "Fit log" }).getByRole("listitem");

test("the fit log follows the stages of the mode and how the fit ended", async ({
  page,
}) => {
  await openFit(page);
  await finishWith(page, { iterations: 3 });
  await toResults(page);

  await expect(logSteps(page)).toHaveText([
    /^\dStart values\s*The values on the fit screen$/,
    /^\dFit to S\s*Finds m₂\/m₁, Eg, μ, in each of 3 iterations$/,
    /^\dFit to ρ\s*Finds A, B, in each of 3 iterations$/,
    /^\dNumerically settled\s*The numerical stop criteria were met; physical adequacy and uncertainty have not been assessed\.$/,
  ]);
});

test("a fit stopped by the user says where", async ({ page }) => {
  await openFit(page);
  await clickRun(page);
  await send(page, { type: "started" });
  await send(page, {
    type: "iteration",
    iteration: 2,
    parameters: { band_gap: 950 },
  });
  await page.getByRole("button", { name: "Stop" }).click();
  await toResults(page);

  await expect(logSteps(page).last()).toHaveText(
    /^\dStopped\s*Stopped by the user after iteration 2\.$/,
  );
});

test("a start estimated from the data says so", async ({ page }) => {
  await openFit(page, (opened) =>
    opened.route("**/api/start", (route) => {
      const body = route.request().postDataJSON() as {
        start: Record<string, number>;
      };

      return route.fulfill({
        json: {
          values: { ...body.start, mu_300_k: -700 },
          source: "prefit",
          carrier_type: "p",
          carrier_type_from_s: true,
          chi2: 3,
          chi2_given: 3000,
          hall_sign_conflict: false,
        },
      });
    }),
  );
  // Legacy DPB has no estimate; one band has.
  await bands(page, 1);
  await expect(
    page.locator('[data-slot="badge"]').filter({ hasText: /^Initial guess/ }),
  ).toBeVisible();
  await finishWith(page);
  await toResults(page);

  await expect(logSteps(page).first()).toHaveText(
    /^\dStart values\s*Start estimated from the data$/,
  );
});

// Synthetic curves; the measured response can carry an active warning for export tests.
const DERIVED: Record<string, Record<string, number[]>> = {
  chemical_potential: { chemical_potential_k: [-100, 0, 100] },
  electrical_conductivity: { electrical_conductivity_s_per_m: [1e5, 8e4, 6e4] },
  thermal_conductivity: {
    thermal_conductivity_w_per_m_k: [0.5, 1, 1.5],
    thermal_conductivity_bipolar_w_per_m_k: [0.1, 0.4, 1.2],
  },
  lorenz_number: {
    lorenz_number_w_ohm_per_k2: [3e-8, 5e-8, 4e-8],
    lorenz_number_band_1_w_ohm_per_k2: [2e-8, 2.2e-8, 2.3e-8],
    lorenz_number_band_2_w_ohm_per_k2: [1.8e-8, 2e-8, 2.1e-8],
  },
  seebeck_by_band: {
    seebeck_band_1_v_per_k: [2e-4, 3e-4, 2e-4],
    seebeck_band_2_v_per_k: [-1e-4, -1e-4, -5e-5],
  },
  carrier_concentration_by_band: {
    carrier_concentration_band_1_per_cm3: [1e19, 2e19, 3e19],
    carrier_concentration_band_2_per_cm3: [1e18, 2e18, 3e18],
  },
};

// The curves of the graphs that only the charts draw, which no export asks for.
const CHART_ONLY: Record<string, Record<string, number[]>> = {
  power_factor: { power_factor_w_per_m_k2: [1e-3, 1.5e-3, 1.2e-3] },
  weighted_mobility: {
    weighted_mobility_band_1_cm2_per_v_s: [300, 200, 150],
    weighted_mobility_band_2_cm2_per_v_s: [250, 180, 120],
    weighted_mobility_snyder_cm2_per_v_s: [280, 190, 140],
  },
};

const serveCurves = async (page: Page) => {
  await page.route(/\/api\/models(?:\?.*)?$/, (route) =>
    route.fulfill({ json: MODELS_WITH_SEEBECK_ISSUE }),
  );
  const kinds: string[] = [];
  await page.route("**/api/calc", (route) => {
    const body = route.request().postDataJSON() as {
      kind?: string;
      scattering: string | null;
    };
    const kind = body.kind ?? "measured";
    kinds.push(kind);

    return route.fulfill({
      json: {
        ...CALC,
        curves:
          kind === "measured"
            ? { ...CALC.curves, resistivity_ohm_m: [1e-5, 2e-5, 3e-5] }
            : (DERIVED[kind] ?? CHART_ONLY[kind]),
        rmse: kind === "measured" ? RMSE : {},
        known_issues:
          body.scattering !== "ionized"
            ? []
            : kind === "measured"
              ? [SYNTHETIC_SEEBECK_ISSUE.id]
              : [],
      },
    });
  });

  return kinds;
};

const graph = (page: Page, name: string) =>
  page.getByRole("region", { name: "Additional graphs" }).getByRole("region", {
    name: new RegExp(`^${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`),
  });

test("the additional graphs draw each curve the mode offers", async ({
  page,
}) => {
  await openFit(page, serveCurves);
  await finishWith(page);
  await toResults(page);

  for (const name of [
    "Chemical potential μ(T)",
    "Band contributions",
    "Carrier concentration by band",
    "Lorenz number L(T)",
    "Thermal conductivity κe(T)",
    "Bipolar thermal conductivity κbip(T)",
  ]) {
    await expect(
      graph(page, name).locator(".scatterlayer .trace path.js-line").first(),
    ).toBeVisible();
  }
  await expect(graph(page, "Thermal conductivity")).toContainText(
    "The electronic part only",
  );
  await expect(graph(page, "Lorenz number")).toContainText(
    "leaves out the bipolar heat current",
  );
  await expect(graph(page, "Lorenz number")).toContainText("L / (10⁻⁸ W·Ω/K²)");
  await expect(graph(page, "Lorenz number")).not.toContainText("L / L₀");
  await expect(graph(page, "Bipolar thermal conductivity")).toContainText(
    "between bands with different S",
  );
  // σ(T) is a chart of its own above, not one of these.
  await expect(graph(page, "Conductivity σ(T)")).toHaveCount(0);
  // DPB S + ρ has no R_H data to size n.
  await expect(graph(page, "Carrier concentration")).toContainText(
    "uses m₁ = 1",
  );
  await expect(page.getByText("unreliable")).toHaveCount(0);
});

test("a measured S warning follows its total into the band graph", async ({
  page,
}) => {
  await openFit(page, serveCurves);
  await page.getByRole("combobox", { name: "Scattering" }).click();
  await page.getByRole("option", { name: /Ionized impurities/ }).click();
  await finishWith(page);
  await toResults(page);

  for (const name of [
    "Bipolar thermal conductivity",
    "Thermal conductivity",
    "Lorenz number",
  ]) {
    await expect(
      graph(page, name).getByText("unreliable", { exact: true }),
    ).toHaveCount(0);
  }
  await expect(
    graph(page, "Chemical potential").getByText("unreliable"),
  ).toHaveCount(0);
  // The total of S drawn with the bands has its own flag, and κ_bip, which does not draw it, has not.
  await expect(graph(page, "Band contributions")).toContainText(
    "Unreliable: A known error applies to this result.",
  );
  await expect(graph(page, "Bipolar thermal conductivity")).not.toContainText(
    "A known error applies to this result.",
  );
  await expect(graph(page, "Band contributions")).not.toContainText(
    "DPB RH is half",
  );
});

test("in S mode, the graphs that need ρ say so, and nothing is asked for them", async ({
  page,
}) => {
  let kinds: string[] = [];
  await openFit(page, async (opened) => {
    kinds = await serveCurves(opened);
  });
  await page.getByRole("radio", { name: "S", exact: true }).click();
  await finishWith(page);
  await toResults(page);

  for (const name of [
    "Bipolar thermal conductivity",
    "Thermal conductivity",
    "Lorenz number",
  ]) {
    await expect(graph(page, name)).toContainText("Needs ρ(T)");
  }
  // A graph the mode does not offer has nothing to download.
  await expect(
    page.getByRole("button", {
      name: /^Download the data of Bipolar thermal conductivity/,
    }),
  ).toBeDisabled();
  // Once the others are drawn, their requests are all out.
  await expect(
    graph(page, "Chemical potential")
      .locator(".scatterlayer .trace path.js-line")
      .first(),
  ).toBeVisible();
  await page.waitForTimeout(400);
  expect(kinds).not.toContain("electrical_conductivity");
  expect(kinds).not.toContain("thermal_conductivity");
  expect(kinds).not.toContain("lorenz_number");
});

const downloaded = async (page: Page, button: string): Promise<string> => {
  const [file] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: button }).click(),
  ]);
  const path = await file.path();

  return readFileSync(path, "utf8");
};

test("Data to file has the data, and the curves before and after the fit", async ({
  page,
}) => {
  const bodies: { parameters: Record<string, number> }[] = [];
  await openFit(page, (opened) =>
    opened.route("**/api/calc", (route) => {
      const body = route.request().postDataJSON() as {
        kind?: string;
        parameters: Record<string, number>;
      };

      if (body.kind === undefined) {
        bodies.push(body);
      }

      return route.fulfill({
        json: {
          ...CALC,
          core_version: "0.1.0",
          curves: {
            seebeck_v_per_k: [1e-4, 2e-4, 3e-4],
            resistivity_ohm_m: [1e-5, 2e-5, 3e-5],
          },
          rmse: RMSE,
        },
      });
    }),
  );
  await finishWith(page, { core_version: "0.0.0" });
  await toResults(page);

  bodies.length = 0;
  const file = (await inFormat(page, "Text", "Data to file", true)).toString(
    "utf8",
  );
  const lines = file.split("\n");
  expect(lines[0]).toMatch(/^# SeeBand Web /);
  expect(lines).toContain("# Model DPB, fit mode S + ρ");
  expect(lines).toContain("# Fit core 0.0.0");
  expect(lines).toContain("# Curve core 0.1.0");
  expect(lines).toContain("# Fit converged, 5 iterations");
  const legends = lines.find((line) => line.startsWith("Temperature"));
  // The other graphs against T follow, which this route answers with the same curves.
  expect(legends?.split("\t").slice(0, 12)).toEqual([
    "Temperature [K]",
    "Experimental Seebeck coefficient [V/K]",
    "Temperature [K]",
    "Pre-fit Seebeck coefficient [V/K]",
    "Temperature [K]",
    "Fit Seebeck coefficient [V/K]",
    "Temperature [K]",
    "Experimental electrical resistivity [Ohm*m]",
    "Temperature [K]",
    "Pre-fit electrical resistivity [Ohm*m]",
    "Temperature [K]",
    "Fit electrical resistivity [Ohm*m]",
  ]);
  // The curve before the fit is of the values it started from, E_g = 1000 K by default, and the
  // other of the fitted ones.
  // The page's own live curve may ask once more for the fitted values.
  expect(new Set(bodies.map(({ parameters }) => parameters.band_gap))).toEqual(
    new Set([1000, 900]),
  );
});

test("by default, Data to file has the parameters, the data and the fitted curve only", async ({
  page,
}) => {
  await openFit(page, serveCurves);
  await finishWith(page, { core_version: "0.0.0" });
  await toResults(page);

  const lines = (await inFormat(page, "Text")).toString("utf8").split("\n");
  expect(lines[0]).toMatch(/^# SeeBand Web /);
  expect(lines).toContain("# Model DPB, fit mode S + ρ");
  expect(lines).toContain("# Fit converged, 5 iterations");
  expect(lines).toContain("# Parameter\tValue\tStatus");
  expect(lines.some((line) => line.includes("core"))).toBe(false);
  expect(
    lines.find((line) => line.startsWith("Temperature"))?.split("\t"),
  ).toEqual([
    "Temperature [K]",
    "Experimental Seebeck coefficient [V/K]",
    "Temperature [K]",
    "Fit Seebeck coefficient [V/K]",
    "Temperature [K]",
    "Experimental electrical resistivity [Ohm*m]",
    "Temperature [K]",
    "Fit electrical resistivity [Ohm*m]",
  ]);

  // The full summary adds every graph against T, and the dialog says what each holds.
  const full = (await inFormat(page, "Text", "Data to file", true)).toString(
    "utf8",
  );
  expect(full).toContain("Pre-fit Seebeck coefficient [V/K]");
  expect(full).toContain("Chemical potential [eV]");
  expect(full).toContain("Power factor S^2/rho [W/(m*K^2)]");
});

test("the Full summary switch explains itself, and a ZIP is always full", async ({
  page,
}) => {
  await openFit(page);
  await page.getByRole("button", { name: "Data to file" }).click();
  const dialog = page.getByRole("dialog", { name: "Data to file" });
  const full = dialog.getByRole("switch", { name: "Full summary" });
  await expect(full).not.toBeChecked();
  await expect(full).toHaveAccessibleDescription(/^Always: how the fit ended/);
  // The keyboard opens the hint, as does the mouse.
  await expect(page.getByRole("tooltip")).toHaveCount(0);
  await full.focus();
  await expect(page.getByRole("tooltip")).toContainText(
    "Full summary adds versions",
  );
  await full.hover();
  await expect(page.getByRole("tooltip")).toContainText(
    "Full summary adds versions",
  );
  await page.mouse.move(0, 0);
  await dialog.getByRole("radio", { name: /^ZIP, a file each/ }).click();
  await expect(full).toBeChecked();
  await expect(full).toHaveAttribute("aria-disabled", "true");
  // Playwright waits for an aria-disabled control; a user's click does nothing.
  await full.click({ force: true });
  await expect(full).toBeChecked();
});

test("Parameters to file has each value, its unit and how it was found", async ({
  page,
}) => {
  await openFit(page);
  await finishWith(page, {
    at_bounds: ["band_gap"],
    parameter_status: { ...RESULT.parameter_status, band_gap: "at_bound" },
  });

  // From the fit screen, as from the results.
  const file = (await inFormat(page, "Text", "Parameters to file")).toString(
    "utf8",
  );
  const lines = file.split("\n");
  expect(lines).toContain("Parameter\tValue\tStatus");
  expect(lines).toContain(
    "E_g (position of band 2) [eV]\t0.07755599935930661\tat bound",
  );
  expect(lines).toContain("N1, N2 (band degeneracies)\t1, 1\tfixed");

  const csv = (
    await inFormat(page, "CSV, one table", "Parameters to file")
  ).toString("utf8");
  expect(csv.split("\n")).toContain(
    "band_gap,E_g,position of band 2,eV,0.07755599935930661,at bound",
  );
});

test("each additional graph downloads its own curves and flags", async ({
  page,
}) => {
  await openFit(page, serveCurves);
  await page.getByRole("combobox", { name: "Scattering" }).click();
  await page.getByRole("option", { name: /Ionized impurities/ }).click();
  await finishWith(page);
  await toResults(page);
  await expect(
    graph(page, "Band contributions")
      .locator(".scatterlayer .trace path.js-line")
      .first(),
  ).toBeVisible();

  const file = await downloaded(
    page,
    "Download the data of Band contributions",
  );
  const lines = file.split("\n");
  expect(lines).toContain(
    "# Unreliable: A known error applies to this result. (synthetic_seebeck_issue)",
  );
  expect(
    lines.find((line) => line.startsWith("Temperature"))?.split("\t"),
  ).toEqual([
    "Temperature [K]",
    "Total Seebeck coefficient [V/K]",
    "Seebeck coefficient of band 1 [V/K]",
    "Seebeck coefficient of band 2 [V/K]",
  ]);
});

test("μ downloads in eV, as the screen shows it", async ({ page }) => {
  await openFit(page, serveCurves);
  await finishWith(page);
  await toResults(page);
  await expect(
    graph(page, "Chemical potential μ(T)")
      .locator(".scatterlayer .trace path.js-line")
      .first(),
  ).toBeVisible();

  const file = await downloaded(
    page,
    "Download the data of Chemical potential μ(T)",
  );
  const rows = file
    .split("\n")
    .filter((line) => line !== "" && !line.startsWith("#"));
  // From -100, 0 and 100 K.
  expect(rows[0]).toBe("Temperature [K]\tChemical potential [eV]");
  expect(rows.slice(1).map((row) => row.split("\t")[1])).toEqual([
    "-0.008617333262145178",
    "0",
    "0.008617333262145178",
  ]);
});

test("a failed export says so, and downloads nothing", async ({ page }) => {
  await openFit(page);
  await finishWith(page);
  await toResults(page);
  await page.unroute("**/api/calc");
  await page.route("**/api/calc", (route) =>
    route.fulfill({ status: 500, json: { code: "internal_error" } }),
  );
  let downloads = 0;
  page.on("download", () => {
    downloads += 1;
  });

  await page.getByRole("button", { name: "Data to file" }).click();
  await page
    .getByRole("dialog", { name: "Data to file", exact: true })
    .getByRole("button", { name: "Download", exact: true })
    .click();

  await expect(
    page.getByText(
      "The file could not be made, as the server did not answer. Try again.",
    ),
  ).toBeVisible();
  expect(downloads).toBe(0);
});

/** An export, in a format chosen in its dialog. */
const inFormat = async (
  page: Page,
  format: string,
  button = "Data to file",
  full = false,
): Promise<Buffer> => {
  await page.getByRole("button", { name: button }).click();
  await page.getByRole("radio", { name: new RegExp(`^${format}`) }).click();

  if (full) {
    await page.getByRole("switch", { name: "Full summary" }).click();
  }
  const [file] = await Promise.all([
    page.waitForEvent("download"),
    page
      .getByRole("dialog", { name: button, exact: true })
      .getByRole("button", { name: "Download", exact: true })
      .click(),
  ]);

  return readFileSync(await file.path());
};

test("Data to file also gives a CSV, and a ZIP of plain tables", async ({
  page,
}) => {
  await openFit(page, serveCurves);
  await finishWith(page);
  await toResults(page);

  const csv = (await inFormat(page, "CSV, one table")).toString("utf8");
  expect(csv).toContain("\nquantity,curve,temperature_k,value,unit\n");
  expect(csv).toMatch(/\nseebeck,fit,100,0\.0001,V\/K\n/);

  const zip = unzipSync(
    new Uint8Array(await inFormat(page, "ZIP, a file each")),
  );
  expect(Object.keys(zip)).toEqual(
    expect.arrayContaining([
      "metadata.txt",
      "parameters.txt",
      "data/seebeck.txt",
      "data/resistivity.txt",
      "curves/pre-fit.txt",
      "curves/fit.txt",
      "graphs/chemical_potential.txt",
      "graphs/carrier_concentration_by_band.txt",
    ]),
  );
  expect(strFromU8(zip["data/seebeck.txt"] ?? new Uint8Array())).toMatch(
    /\nT \[K\]\tS \[V\/K\]\n/,
  );
});

test("a ZIP of a fit with bounds of the user's holds them, the start values and the RMSE", async ({
  page,
}) => {
  await openFit(page, serveCurves);
  await page.getByRole("button", { name: "Edit bounds" }).click();
  await page
    .getByRole("textbox", { name: "Eg, lower bound", exact: true })
    .fill("0,05");
  await page
    .getByRole("textbox", { name: "Eg, upper bound", exact: true })
    .fill("0,12");
  await page.getByRole("button", { name: "Done" }).click();
  await finishWith(page);
  await toResults(page);

  const zip = unzipSync(
    new Uint8Array(await inFormat(page, "ZIP, a file each")),
  );
  const metadata = strFromU8(zip["metadata.txt"] ?? new Uint8Array());
  expect(metadata).toMatch(
    /\nBounds: [^\n]*E_g 0\.05 eV to 0\.12 eV \(set by the user\)/,
  );
  expect(metadata).toMatch(
    /\nStart values, from the values on the fit screen: m₂\/m₁ = /,
  );
  expect(metadata).toContain("\nRMSE S of the fitted curve: 111 µV/K\n");
  expect(metadata).toMatch(/^SeeBand Web \S+ \(commit [0-9a-f]{12}(-dirty)?\)/);
});

/** Opens a session file through the chooser of Open session, which leaves no input in the page. */
const openSession = async (
  page: Page,
  file: { name: string; mimeType: string; buffer: Buffer },
) => {
  const [chooser] = await Promise.all([
    page.waitForEvent("filechooser"),
    page.getByRole("button", { name: "Open session" }).click(),
  ]);
  await chooser.setFiles(file);
};

test("a session saved to file opens in a new tab as it was, and fits again with the same inputs", async ({
  page,
}) => {
  // Only DPB with its band order goes into a file, as a server describes it.
  await openFit(page, (tab) => serveModels(tab, EXPLICIT_MODELS));
  await page.getByRole("button", { name: "Edit bounds" }).click();
  await page
    .getByRole("textbox", { name: "Δ, lower bound", exact: true })
    .fill("0,05");
  await page
    .getByRole("textbox", { name: "Δ, upper bound", exact: true })
    .fill("0,12");
  await page.getByRole("button", { name: "Done" }).click();
  await finishWith(page, {
    parameters: { mass_ratio: 0.5, band_offset_k: 900, mu_300_k: -50 },
  });

  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Session to file" }).first().click(),
  ]);
  expect(download.suggestedFilename()).toBe("seeband-session.json");
  const saved = readFileSync(await download.path());
  const file = JSON.parse(saved.toString("utf8")) as {
    format: string;
    fit: { request: Record<string, unknown> | null } | null;
  };
  expect(file.format).toBe("seeband-session");
  expect(file.fit?.request).not.toBeNull();

  const other = await page.context().newPage();
  await stub(other);
  await serveModels(other, EXPLICIT_MODELS);
  await other.goto("/fit");
  await expect(other.getByRole("slider", { name: "μ" })).toBeVisible();
  await openSession(other, {
    name: "seeband-session.json",
    mimeType: "application/json",
    buffer: saved,
  });

  await expect(
    other.getByText(/^Opened from a session file saved /),
  ).toBeVisible();
  // The fit shows as it was, not run again.
  await expect(
    other
      .locator('[data-slot="badge"]')
      .filter({ hasText: /^Numerically settled/ }),
  ).toBeVisible();
  for (const name of ["m₂/m₁", "Δ", "μ"]) {
    await expect(other.getByRole("textbox", { name, exact: true })).toHaveValue(
      await page.getByRole("textbox", { name, exact: true }).inputValue(),
    );
  }

  await clickRun(other);
  const bodies = await other.evaluate(() => window.fitTest.bodies);
  const again = bodies.at(-1) as unknown as Record<string, unknown>;
  const first = file.fit?.request ?? {};
  // The same inputs: everything but the start, which is now the fit's own values.
  for (const key of Object.keys(first).filter((key) => key !== "start")) {
    expect(again[key], key).toEqual(first[key]);
  }
  // The bounds the user set, in core units: 0,05 to 0,12 eV.
  const bounds = again.bounds as {
    band_offset_k: { lower: number; upper: number };
  };
  expect(bounds.band_offset_k.lower * 8.617333262e-5).toBeCloseTo(0.05, 10);
  expect(bounds.band_offset_k.upper * 8.617333262e-5).toBeCloseTo(0.12, 10);
});

test("a session cannot be opened while a fit runs", async ({ page }) => {
  await openFit(page);
  const open = page.getByRole("button", { name: "Open session" });
  await expect(open).toBeEnabled();
  await clickRun(page);
  await send(page, { type: "started" });
  await expect(open).toBeDisabled();
  await send(page, { type: "done", result: RESULT });
  await expect(open).toBeEnabled();
});

test("a file that is not a session says so, and changes nothing", async ({
  page,
}) => {
  await openFit(page);
  await openSession(page, {
    name: "other.json",
    mimeType: "application/json",
    buffer: Buffer.from('{"format":"other"}'),
  });
  await expect(
    page.getByText("This file is not a SeeBand session file."),
  ).toBeVisible();
  await expect(page.getByText(/^2 points/)).toHaveCount(2);
});

test("the ZIP holds the session too", async ({ page }) => {
  await openFit(page, serveCurves);
  await finishWith(page);
  await toResults(page);

  const zip = unzipSync(
    new Uint8Array(await inFormat(page, "ZIP, a file each")),
  );
  const session = JSON.parse(
    strFromU8(zip["seeband-session.json"] ?? new Uint8Array()),
  ) as { format: string };
  expect(session.format).toBe("seeband-session");
});

test("ZIP export respects occupied calculation slots and retries temporary admission limits", async ({
  page,
}) => {
  await openFit(page, serveCurves);
  await finishWith(page, { core_version: "fit-core" });
  await toResults(page);
  await expect(
    graph(page, "Chemical potential μ(T)")
      .locator(".scatterlayer .trace path.js-line")
      .first(),
  ).toBeVisible();

  let active = 0;
  let peak = 0;
  let rejected = 0;
  let first = true;
  const accepted: string[] = [];
  await page.route("**/api/calc", async (route) => {
    // The real per-client limit is four; three slots may belong to live Results curves.
    if (first || active + 3 >= 4) {
      first = false;
      rejected += 1;
      await route.fulfill({
        status: 429,
        headers: { "Retry-After": "1" },
        json: { code: "client_calc_limit", message: "Busy", details: [] },
      });

      return;
    }
    active += 1;
    peak = Math.max(peak, active);
    const { kind = "measured" } = route.request().postDataJSON() as {
      kind?: string;
    };
    accepted.push(kind);
    await new Promise((resolve) => setTimeout(resolve, 100));
    await route.fulfill({
      json: {
        ...CALC,
        core_version: "export-core",
        curves:
          kind === "measured"
            ? CALC.curves
            : (DERIVED[kind] ?? CHART_ONLY[kind]),
        rmse: kind === "measured" ? RMSE : {},
      },
    });
    active -= 1;
  });

  const zip = unzipSync(
    new Uint8Array(await inFormat(page, "ZIP, a file each")),
  );
  expect(peak).toBe(1);
  expect(rejected).toBe(1);
  expect(accepted.filter((kind) => kind === "measured")).toHaveLength(2);
  for (const kind of Object.keys(DERIVED)) {
    expect(zip[`graphs/${kind}.txt`], kind).toBeDefined();
  }
  expect(zip["curves/pre-fit.txt"]).toBeDefined();
  expect(zip["curves/fit.txt"]).toBeDefined();
  const metadata = strFromU8(zip["metadata.txt"] ?? new Uint8Array());
  expect(metadata).toContain("Fit core fit-core");
  expect(metadata).toContain("Curve core export-core");
  // Every curve asked for is there. The sweep of Pisarenko and Jonker, which this test does not
  // serve, is named as missing, as are the charts that legacy DPB S + ρ has nothing to draw on.
  expect(
    metadata.split("\n").filter((line) => line.startsWith("Not in this ZIP")),
  ).toEqual([
    "Not in this ZIP: graphs/hall_mobility.csv, as its chart has nothing to draw for this model, fit mode or data",
    "Not in this ZIP: graphs/weighted_mobility.csv, as its chart has nothing to draw for this model, fit mode or data",
    "Not in this ZIP: graphs/pisarenko.csv, as its curve could not be asked for",
    "Not in this ZIP: graphs/jonker.csv, as its curve could not be asked for",
  ]);
  expect(zip["graphs/power_factor.csv"]).toBeDefined();
});

for (const status of [429, 503]) {
  test(`ZIP export stops after bounded retries of HTTP ${String(status)}`, async ({
    page,
  }) => {
    await openFit(page, serveCurves);
    await finishWith(page);
    await toResults(page);
    let attempts = 0;
    await page.route("**/api/calc", async (route) => {
      const { parameters } = route.request().postDataJSON() as {
        parameters: { band_gap: number };
      };

      // Only the export asks for the pre-fit values; live Results uses the fitted gap, 900 K.
      if (parameters.band_gap !== 1000) {
        await route.fallback();

        return;
      }
      attempts += 1;
      await route.fulfill({
        status,
        headers: { "Retry-After": "0" },
        json: { code: "server_busy", message: "Busy", details: [] },
      });
    });
    let downloads = 0;
    page.on("download", () => {
      downloads += 1;
    });
    await page.getByRole("button", { name: "Data to file" }).click();
    await page.getByRole("radio", { name: /^ZIP, a file each/ }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Download", exact: true })
      .click();
    await expect(
      page.getByText(
        "The file could not be made, as the server did not answer. Try again.",
      ),
    ).toBeVisible();
    expect(attempts).toBe(3);
    expect(downloads).toBe(0);
  });
}

test("ZIP export downloads nothing when an additional calculation fails", async ({
  page,
}) => {
  await openFit(page, serveCurves);
  await finishWith(page);
  await toResults(page);
  await page.route("**/api/calc", async (route) => {
    const { kind } = route.request().postDataJSON() as { kind?: string };

    if (kind !== "thermal_conductivity") {
      await route.fallback();

      return;
    }
    await route.fulfill({
      status: 500,
      json: { code: "internal_error", message: "Failed", details: [] },
    });
  });
  let downloads = 0;
  page.on("download", () => {
    downloads += 1;
  });
  await page.getByRole("button", { name: "Data to file" }).click();
  await page.getByRole("radio", { name: /^ZIP, a file each/ }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Download", exact: true })
    .click();
  await expect(
    page.getByText(
      "The file could not be made, as the server did not answer. Try again.",
    ),
  ).toBeVisible();
  expect(downloads).toBe(0);
});

test("the dialog of Data to file starts on text, says what each format is, and closes", async ({
  page,
}) => {
  await openFit(page);
  await page.getByRole("button", { name: "Data to file" }).click();

  const dialog = page.getByRole("dialog", { name: "Data to file" });
  await expect(dialog.getByRole("radio")).toHaveCount(3);
  await expect(dialog.getByRole("radio", { name: /^Text/ })).toBeChecked();
  await expect(
    dialog.getByRole("radio", { name: /^CSV, one table/ }),
  ).toHaveAccessibleDescription(/for pandas or R/);
  await expect(dialog.getByText(/JSON/)).toHaveCount(0);

  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Data to file" }),
  ).toBeFocused();
});

test("during a fit, the curve before it still comes from its start, and the file says it runs", async ({
  page,
}) => {
  // A curve that shows the E_g it was calculated with.
  await openFit(page, (opened) =>
    opened.route("**/api/calc", (route) => {
      const body = route.request().postDataJSON() as {
        parameters: Record<string, number>;
      };
      const gap = body.parameters.band_gap ?? 0;

      return route.fulfill({
        json: {
          ...CALC,
          curves: {
            seebeck_v_per_k: [gap, gap, gap],
            resistivity_ohm_m: [1, 1, 1],
          },
          rmse: RMSE,
        },
      });
    }),
  );
  await clickRun(page);
  await send(page, { type: "started" });
  await send(page, {
    type: "iteration",
    iteration: 2,
    parameters: { band_gap: 950 },
  });
  await expect(
    page.getByRole("textbox", { name: "Eg", exact: true }),
  ).toHaveValue("0,082");

  // The curve before the fit is in the full summary.
  const lines = (await inFormat(page, "Text", "Data to file", true))
    .toString("utf8")
    .split("\n");
  expect(lines).toContain(
    "# A fit is running, at iteration 2: no fitted curve yet",
  );
  const legends =
    lines.find((line) => line.startsWith("Temperature"))?.split("\t") ?? [];
  const preFit = legends.indexOf("Pre-fit Seebeck coefficient [V/K]");
  expect(legends).not.toContain("Fit Seebeck coefficient [V/K]");
  const first = lines[lines.indexOf(legends.join("\t")) + 1]?.split("\t") ?? [];
  expect(first[preFit]).toBe("1000");
});

test("a fit that ends while the server answers does not change the file's header", async ({
  page,
}) => {
  await openFit(page);
  await clickRun(page);
  await send(page, { type: "started" });
  // The export's curves wait until the fit has ended.
  const held: (() => void)[] = [];
  await page.unroute("**/api/calc");
  await page.route("**/api/calc", async (route) => {
    await new Promise<void>((resolve) => {
      held.push(resolve);
    });
    await route.fulfill({ json: { ...CALC, rmse: RMSE } });
  });

  await page.getByRole("button", { name: "Data to file" }).click();
  await page.getByRole("radio", { name: /^Text/ }).click();
  const download = page.waitForEvent("download");
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Download", exact: true })
    .click();
  await expect.poll(() => held.length).toBeGreaterThan(0);
  await send(page, { type: "done", result: RESULT });
  await expect(page.getByRole("button", { name: "Run fit" })).toBeVisible();
  for (const release of held.splice(0)) {
    release();
  }
  await page.unroute("**/api/calc");
  await page.route("**/api/calc", (route) =>
    route.fulfill({ json: { ...CALC, rmse: RMSE } }),
  );

  const lines = readFileSync(await (await download).path(), "utf8").split("\n");
  expect(lines).toContain("# A fit is running: no fitted curve yet");
  expect(lines).not.toContain("# Fit converged, 5 iterations");
});

test("Report (PDF) prints the results with each chart as a picture, and only them", async ({
  page,
}) => {
  await page.addInitScript(() => {
    (window as Window & { printed?: number }).printed = 0;
    window.print = () => {
      const counted = window as Window & { printed?: number };
      counted.printed = (counted.printed ?? 0) + 1;
    };
  });
  await openFit(page, serveCurves);
  await finishWith(page, { core_version: "0.0.0" });
  await toResults(page);

  await page.getByRole("button", { name: "Report (PDF)" }).click();
  await expect
    .poll(() =>
      page.evaluate(() => (window as Window & { printed?: number }).printed),
    )
    .toBe(1);

  // S and ρ of the mode, then the six additional graphs.
  // Hidden on screen, so by their text rather than their role.
  const pictures = page.locator('img[alt^="Chart: "]');
  await expect(pictures).toHaveCount(8);
  await expect(pictures.first()).toHaveAttribute(
    "src",
    /^data:image\/png;base64,/,
  );
  // Real pictures, at twice their printed size.
  expect(
    await pictures
      .first()
      .evaluate((picture: HTMLImageElement) => [
        picture.naturalWidth,
        picture.naturalHeight,
      ]),
  ).toEqual([720, 520]);
  const report = page.locator('section[aria-label="Charts"]');
  await expect(report).toContainText("Measurements · Model");
  await expect(report).toContainText(
    "Total S · band 1 contribution · band 2 contribution",
  );

  // On screen, the report's parts stay out of the way.
  await expect(report).toBeHidden();
  await expect(page.getByText("SeeBand Web report")).toBeHidden();

  await page.emulateMedia({ media: "print" });
  await expect(report).toBeVisible();
  await expect(page.getByText("SeeBand Web report")).toBeVisible();
  await expect(page.getByText("Fit core 0.0.0", { exact: true })).toBeVisible();
  await expect(
    page.getByText(/^S: f0\.txt, 2 points, 100–200 K$/),
  ).toBeVisible();
  await expect(page.locator(".sb-header")).toBeHidden();
  await expect(page.getByRole("button", { name: "Report (PDF)" })).toBeHidden();
  await expect(page.getByRole("button", { name: "Data to file" })).toBeHidden();
  await expect(
    page.getByRole("region", { name: "Additional graphs" }),
  ).toBeHidden();
  await expect(
    page.getByRole("table", { name: "Fit parameters" }),
  ).toBeVisible();
  await expect(page.getByRole("list", { name: "Fit log" })).toBeHidden();
  // A chart's note goes with it.
  await expect(report).toContainText("uses m₁ = 1");

  // After printing, the pictures go, as they would be of old values by the next print.
  await page.evaluate(() => window.dispatchEvent(new Event("afterprint")));
  await expect(pictures).toHaveCount(0);
});

test("a report names each chart the mode does not draw, and why", async ({
  page,
}) => {
  await page.addInitScript(() => {
    window.print = () => undefined;
  });
  await openFit(page, serveCurves);
  await page.getByRole("radio", { name: "S", exact: true }).click();
  await finishWith(page);
  await toResults(page);
  await page.getByRole("button", { name: "Report (PDF)" }).click();

  const report = page.locator('section[aria-label="Charts"]');
  await expect(page.locator('img[alt^="Chart: "]').first()).toBeAttached();
  await expect(report).toContainText(
    "Lorenz number L(T): not drawn. Needs ρ(T):",
  );
  await expect(report).toContainText(
    "Thermal conductivity κe(T): not drawn. Needs ρ(T):",
  );
});

test("a report that cannot be prepared says so, and prints nothing", async ({
  page,
}) => {
  await page.addInitScript(() => {
    (window as Window & { printed?: number }).printed = 0;
    window.print = () => {
      const counted = window as Window & { printed?: number };
      counted.printed = (counted.printed ?? 0) + 1;
    };
    // No picture can be made of a chart.
    HTMLCanvasElement.prototype.toDataURL = () => {
      throw new Error("no canvas");
    };
  });
  await openFit(page);
  await finishWith(page);
  await toResults(page);

  await page.getByRole("button", { name: "Report (PDF)" }).click();

  // Plotly never answers when a picture fails, so the report gives up after its wait.
  await expect(
    page.getByText("The report could not be prepared. Try again."),
  ).toBeVisible({ timeout: 15_000 });
  expect(
    await page.evaluate(
      () => (window as Window & { printed?: number }).printed,
    ),
  ).toBe(0);
});

test("Results distinguish unavailable RMSE from partial and wholly unavailable curves", async ({
  page,
}) => {
  await openFit(page);
  await finishWith(page);
  await page.route("**/api/calc", (route) => {
    const { kind = "measured" } = route.request().postDataJSON() as {
      kind?: string;
    };

    return route.fulfill({
      json: {
        ...CALC,
        temperature_k: [100, 200, 300],
        curves:
          kind === "thermal_conductivity"
            ? { thermal_conductivity_w_per_m_k: [null, null, null] }
            : kind === "chemical_potential"
              ? { chemical_potential_k: [10, null, 30] }
              : CALC.curves,
        rmse: kind === "measured" ? { resistivity: RMSE.resistivity } : {},
        issues:
          kind === "measured"
            ? [
                {
                  scope: "rmse",
                  quantity: "seebeck",
                  temperature_k: [100],
                  code: "non_finite_result",
                },
              ]
            : kind === "thermal_conductivity"
              ? [
                  {
                    scope: "curve",
                    quantity: "thermal_conductivity_w_per_m_k",
                    temperature_k: [100, 200, 300],
                    code: "non_finite_result",
                  },
                ]
              : kind === "chemical_potential"
                ? [
                    {
                      scope: "curve",
                      quantity: "chemical_potential_k",
                      temperature_k: [200],
                      code: "non_finite_result",
                    },
                  ]
                : [],
      },
    });
  });
  await toResults(page);
  await expect(kpi(page, "RMSE, S")).toContainText(
    "RMSE, S: unavailable at 100 K",
  );
  await expect(kpi(page, "RMSE ρ")).toContainText("22 %");
  await expect(
    page.getByText(/κe.*model curve unavailable at 100; 200; 300 K/),
  ).toBeVisible();
  await expect(
    page.getByText(/μ.*model curve unavailable at 200 K/),
  ).toBeVisible();
  await expect(page.getByText("The RMSE is being calculated.")).toHaveCount(0);
});
