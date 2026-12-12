import { bands } from "./support/bands";
import { expect, test, type Page } from "@playwright/test";
import type { ModelDescription } from "../src/model/selection";

import { show } from "./support/fitScreen";
import { fakeFit, clickRun } from "./support/fakeFit";
import {
  CALC,
  MODELS,
  MODELS_WITH_SEEBECK_ISSUE,
  serveModels,
  SYNTHETIC_SEEBECK_ISSUE,
} from "./support/models";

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
  parameters: { m_eff: 0.5, band_gap: 900, fermi_energy: -50 },
  status: "converged",
  iterations: 5,
  parameter_errors: {},
  parameter_status: {},
  at_bounds: [],
  known_issues: [],
};

const RMSE = {
  seebeck: { value: 111, unit: "uV/K" },
  resistivity: { value: 22, unit: "%" },
};

/** DPB S + ρ with its data, the design's first state. */
async function open(
  page: Page,
  calc: object = { ...CALC, rmse: RMSE },
  models = MODELS,
) {
  await fakeFit(page);
  await serveModels(page, models);
  await page.route("**/api/calc", (route) => route.fulfill({ json: calc }));
  await page.route("**/api/parse", (route) => {
    const { expected } = route.request().postDataJSON() as {
      expected: string;
    };
    return route.fulfill({ json: PARSED(expected) });
  });
  await page.goto("/fit");
  await expect(page.getByRole("slider", { name: "EF" })).toBeVisible();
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
}

const send = (page: Page, event: object) =>
  page.evaluate((value) => {
    window.fitTest.send(value);
  }, event);

async function startFit(page: Page) {
  await clickRun(page);
  await send(page, { type: "started" });
  await expect(page.getByRole("button", { name: "Stop" })).toBeVisible();
}

async function finishWith(page: Page, result: object) {
  await startFit(page);
  await send(page, { type: "done", result: { ...RESULT, ...result } });
  await expect(page.getByRole("button", { name: "Run fit" })).toBeVisible();
}

const table = (page: Page) =>
  page.getByRole("table", { name: "Parameters in use" });
const row = (page: Page, symbol: string) =>
  table(page)
    .getByRole("row")
    .filter({
      has: page.getByRole("cell", {
        name: new RegExp(`^${symbol}(?: at bound)?$`),
      }),
    });
const metric = (page: Page, label: string) =>
  page.locator("dl > div").filter({ hasText: label });
const iterations = (page: Page) => metric(page, "Iterations");
const choose = (page: Page, name: string) =>
  page.getByRole("radio", { name, exact: true }).click();

test("the metrics, and the table with values and bounds, as the design has them", async ({
  page,
}) => {
  await open(page);

  await expect(
    page.getByText("DPB · acPh · range 50–800 K", { exact: true }),
  ).toBeVisible();
  await expect(metric(page, "RMSE, S")).toContainText("111 µV/K");
  await expect(metric(page, "RMSE, ρ")).toContainText("22 %");
  await expect(iterations(page)).toContainText("—");
  await expect(iterations(page)).toContainText("limit 1000");

  await expect(row(page, "Eg")).toContainText("0,09 eV");
  await expect(row(page, "Eg")).toContainText("-1,03 … 1,03");
  await expect(row(page, "m₂/m₁")).toContainText("1,01");
  await expect(row(page, "m₂/m₁")).toContainText("-3 … 3");
  // Only what this scattering uses.
  await expect(row(page, "A")).toHaveCount(1);
  await expect(row(page, "F")).toHaveCount(0);
});

test("a single-pass mode has no iterations, also after a fit", async ({
  page,
}) => {
  await open(page);

  await choose(page, "S");
  await expect(
    page.getByText("DPB · acPh · range 50–800 K", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("Iterations")).toHaveCount(0);
  await expect(page.getByText(/limit \d/)).toHaveCount(0);

  await finishWith(page, { iterations: null });
  await expect(page.getByText("Iterations")).toHaveCount(0);
});

test("a parameter a fit does not change says so instead of bounds", async ({
  page,
}) => {
  await open(page);

  await bands(page, 1);
  await choose(page, "S");

  // One band starts in S + ρ, whose m = -1 mₑ S takes along.
  await expect(row(page, "m")).toContainText("-1 mₑ");
  await expect(row(page, "m")).toContainText("not fitted");
});

test("the table and counter follow a fit", async ({ page }) => {
  await open(page);
  await startFit(page);

  await send(page, {
    type: "iteration",
    iteration: 3,
    parameters: { band_gap: 850.123456 },
  });
  await expect(iterations(page)).toContainText("3");
  await expect(row(page, "Eg")).toContainText("0,07 eV");

  await send(page, { type: "done", result: RESULT });
  await expect(iterations(page)).toContainText("5");
  await expect(row(page, "Eg")).toContainText("0,08 eV");
  await expect(row(page, "m₂/m₁")).toContainText("0,5");
  await expect(page.getByText(/not a converged result/)).toHaveCount(0);
});

test("a value at a bound is marked, and only that one", async ({ page }) => {
  await open(page);

  await finishWith(page, { at_bounds: ["band_gap"] });

  await expect(row(page, "Eg").getByText("at bound")).toBeVisible();
  await expect(table(page).getByText("at bound")).toHaveCount(1);
  await expect(page.getByText(/may have been set by that bound/)).toBeVisible();
});

test("an edit ends what was said about the fit", async ({ page }) => {
  await open(page);
  await finishWith(page, {
    at_bounds: ["band_gap"],
    known_issues: ["fermi_energy_in_gap"],
    iterations: 5,
  });
  await expect(
    page.getByText(/The 0 K Fermi energy is in the DPB gap/),
  ).toBeVisible();

  await page.getByRole("slider", { name: "Eg" }).press("ArrowRight");

  await expect(table(page).getByText("at bound")).toHaveCount(0);
  await expect(page.getByText(/may have been set/)).toHaveCount(0);
  await expect(
    page.getByText(/The 0 K Fermi energy is in the DPB gap/),
  ).toHaveCount(0);
  await expect(iterations(page)).toContainText("—");
});

test("an in-gap Fermi energy explains what the data cannot determine", async ({
  page,
}) => {
  await open(page);
  const warning = page.getByText(
    /The transport data cannot determine where EF is within this gap/,
  );
  await expect(warning).toHaveCount(0);

  await finishWith(page, {
    parameters: { ...RESULT.parameters, fermi_energy: 400 },
    known_issues: ["fermi_energy_in_gap"],
    parameter_status: { fermi_energy: "at_bound" },
    at_bounds: ["fermi_energy"],
  });

  await expect(warning).toBeVisible();
  await expect(row(page, "EF")).toContainText("at bound");
});

test("a fit at its iteration limit says it did not converge", async ({
  page,
}) => {
  await open(page);

  await finishWith(page, { status: "iteration_limit", iterations: 1000 });

  await expect(
    page.getByText(
      "The fit reached its limit of 1000 iterations before it converged, so these values are not a converged result.",
    ),
  ).toBeVisible();
  await expect(iterations(page)).toContainText("1000");
});

test("a stopped fit says what its values are", async ({ page }) => {
  await open(page);
  await startFit(page);
  await page.getByRole("button", { name: "Stop" }).click();
  await expect(page.getByText(/the values it started from/)).toBeVisible();

  await startFit(page);
  await send(page, {
    type: "iteration",
    iteration: 2,
    parameters: { band_gap: 850 },
  });
  await expect(iterations(page)).toContainText("2");
  await page.getByRole("button", { name: "Stop" }).click();

  await expect(page.getByText(/these are its last values/)).toBeVisible();
  await expect(iterations(page)).toContainText("2");
});

test("a failed fit marks no bounds, and says the values are not fitted", async ({
  page,
}) => {
  await open(page);

  await finishWith(page, {
    status: "failed",
    message: "solver_failed",
    iterations: null,
    at_bounds: ["band_gap"],
  });

  await expect(
    page.getByText(/^The fit failed, so these are not a fitted result/),
  ).toBeVisible();
  await expect(table(page).getByText("at bound")).toHaveCount(0);
});

test("a refused fit also says the values are not fitted", async ({ page }) => {
  await open(page);
  await page.evaluate(() => {
    window.fitTest.refuse = {
      status: 422,
      body: { code: "calculation_failed", message: "x", details: [] },
    };
  });

  await clickRun(page);

  await expect(page.getByText(/these are not a fitted result/)).toBeVisible();
});

test("a fit that fails after iterations does not call its values start values", async ({
  page,
}) => {
  await open(page);
  await startFit(page);
  await send(page, {
    type: "iteration",
    iteration: 2,
    parameters: { band_gap: 850 },
  });
  await expect(row(page, "Eg")).toContainText("0,07 eV");

  await send(page, {
    type: "error",
    error: { code: "calculation_failed", message: "x", details: [] },
  });

  await expect(page.getByRole("alert")).toBeVisible();
  await expect(row(page, "Eg")).toContainText("0,07 eV");
  await expect(
    page.getByText(/they are its start values or those of its last iteration/),
  ).toBeVisible();
});

test("a fit the server ended early keeps its marks and flags", async ({
  page,
}) => {
  await open(page);

  await finishWith(page, {
    status: "stopped",
    at_bounds: ["band_gap"],
    known_issues: ["fermi_energy_in_gap"],
  });

  await expect(page.getByText(/these are its last values/)).toBeVisible();
  await expect(row(page, "Eg").getByText("at bound")).toBeVisible();
  await expect(
    page.getByText(/The 0 K Fermi energy is in the DPB gap/),
  ).toBeVisible();
});

for (const [name, change] of [
  [
    "Reset",
    (page: Page) => page.getByRole("button", { name: "Reset" }).click(),
  ],
  ["a change of mode", (page: Page) => choose(page, "S + ρ + RH")],
  [
    "a change of scattering",
    async (page: Page) => {
      await page.getByRole("combobox", { name: "Scattering" }).click();
      await page.getByRole("option", { name: /Ionized impurities/ }).click();
    },
  ],
] as const) {
  test(`${name} ends what was said about the fit`, async ({ page }) => {
    await open(page);
    await finishWith(page, {
      at_bounds: ["band_gap"],
      known_issues: ["fermi_energy_in_gap"],
    });
    await expect(
      page.getByText(/The 0 K Fermi energy is in the DPB gap/),
    ).toBeVisible();

    await change(page);

    await expect(
      page.getByText(/The 0 K Fermi energy is in the DPB gap/),
    ).toHaveCount(0);
    await expect(table(page).getByText("at bound")).toHaveCount(0);
    await expect(page.getByText(/may have been set/)).toHaveCount(0);
  });
}

test("an error of one quantity marks that RMSE, with its text beside it", async ({
  page,
}) => {
  await open(
    page,
    {
      ...CALC,
      rmse: RMSE,
      known_issues: [SYNTHETIC_SEEBECK_ISSUE.id],
    },
    MODELS_WITH_SEEBECK_ISSUE,
  );

  await expect(metric(page, "RMSE, S").getByText("unreliable")).toBeVisible();
  await expect(metric(page, "RMSE, ρ").getByText("unreliable")).toHaveCount(0);
  const text = page.getByText(
    "Unreliable: A known error applies to this result.",
  );
  await expect(text).toBeVisible();

  // The parameters table can still move while the result panel settles, so the order is
  // read until it holds rather than from one snapshot.
  await expect
    .poll(async () => {
      const note = await text.boundingBox();
      const cards = await metric(page, "RMSE, S").boundingBox();
      const parameters = await table(page).boundingBox();
      return (
        note !== null &&
        cards !== null &&
        parameters !== null &&
        note.y > cards.y &&
        note.y < parameters.y
      );
    })
    .toBe(true);
});

test("an error with every measured curve marks each RMSE", async ({ page }) => {
  const models = {
    ...MODELS_WITH_SEEBECK_ISSUE,
    models: MODELS_WITH_SEEBECK_ISSUE.models.map((model) => ({
      ...model,
      fit_modes: model.fit_modes.map((mode) => ({
        ...mode,
        known_issues: mode.known_issues.map((issue) =>
          issue.id === SYNTHETIC_SEEBECK_ISSUE.id
            ? { ...issue, columns: [] }
            : issue,
        ),
      })),
    })),
  };
  await open(
    page,
    {
      ...CALC,
      rmse: RMSE,
      known_issues: [SYNTHETIC_SEEBECK_ISSUE.id],
    },
    models,
  );

  await expect(metric(page, "RMSE, S").getByText("unreliable")).toBeVisible();
  await expect(metric(page, "RMSE, ρ").getByText("unreliable")).toBeVisible();
  await expect(
    page.getByText("Unreliable: A known error applies to this result."),
  ).toBeVisible();
});

test("an error of the fit alone goes under the fitted values, once", async ({
  page,
}) => {
  const fitOnly = {
    ...SYNTHETIC_SEEBECK_ISSUE,
    id: "fit_only",
    curve_kinds: [],
  };
  const models = {
    ...MODELS,
    models: (MODELS.models as ModelDescription[]).map((model) => ({
      ...model,
      fit_modes: model.fit_modes.map((mode) => ({
        ...mode,
        known_issues: [...mode.known_issues, fitOnly],
      })),
    })),
  };
  await open(page, { ...CALC, rmse: RMSE, known_issues: [fitOnly.id] }, models);
  await finishWith(page, { known_issues: [fitOnly.id] });

  const text = page.getByText(
    "Unreliable: A known error applies to this result.",
  );
  await expect(text).toHaveCount(1);
  await expect(page.locator("dl").getByText("unreliable")).toHaveCount(0);

  const note = await text.boundingBox();
  const parameters = await table(page).boundingBox();
  expect(note?.y).toBeGreaterThan(parameters?.y ?? Infinity);
});

test("an unknown error is shown without its id", async ({ page }) => {
  await open(page, {
    ...CALC,
    rmse: RMSE,
    known_issues: ["some_new_issue"],
  });

  await expect(
    page.getByText("Unreliable: A known error applies to this result."),
  ).toBeVisible();
  await expect(page.getByText(/some_new_issue/)).toHaveCount(0);
});

test("More graphs shows μ on the last chart, in view, and Results is a link", async ({
  page,
}) => {
  await open(page);
  const more = page.getByRole("button", { name: "More graphs" });
  await more.scrollIntoViewIfNeeded();

  await more.click();

  const select = page.getByRole("combobox", {
    name: "Quantity shown in chart 4",
  });
  await expect(select).toHaveText("Chemical potential μ(T)");
  await expect(select).toBeInViewport();

  await page.getByRole("link", { name: "Open results" }).click();
  await expect(page).toHaveURL(/\/results$/);
});

test("More graphs leaves the charts as they are when one shows μ", async ({
  page,
}) => {
  await open(page);
  await show(page, "Chemical potential μ(T)", 2);

  await page.getByRole("button", { name: "More graphs" }).click();

  await expect(
    page.getByRole("combobox", { name: "Quantity shown in chart 2" }),
  ).toHaveText("Chemical potential μ(T)");
  await expect(
    page.getByRole("combobox", { name: "Quantity shown in chart 4" }),
  ).toHaveText("Band diagram E(k)");
});

test("More graphs puts μ on the first chart with no measured quantity", async ({
  page,
}) => {
  await open(page);
  await show(page, "Band contributions", 1);

  await page.getByRole("button", { name: "More graphs" }).click();

  await expect(
    page.getByRole("combobox", { name: "Quantity shown in chart 1" }),
  ).toHaveText("Chemical potential μ(T)");
  await expect(
    page.getByRole("combobox", { name: "Quantity shown in chart 4" }),
  ).toHaveText("Band diagram E(k)");
});
