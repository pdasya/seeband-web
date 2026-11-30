import { expect, test, type Page } from "@playwright/test";
import { openData, fitBadges } from "./support/fitScreen";

import { fakeFit, clickRun } from "./support/fakeFit";
import { CALC, serveModels } from "./support/models";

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

async function open(page: Page) {
  await fakeFit(page);
  await serveModels(page);
  await page.route("**/api/parse", (route) => {
    const { expected } = route.request().postDataJSON() as {
      expected: string;
    };
    return route.fulfill({ json: PARSED(expected) });
  });
  await page.goto("/fit");
  await expect(page.getByRole("slider", { name: "EF" })).toBeVisible();
}

/** Fills the next empty slot, as a filled one has no file input, and waits for it to count. */
async function load(page: Page, filled: number) {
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

/** DPB S + ρ, the design's first state, is iterative, and needs these two. */
async function openWithData(page: Page) {
  await open(page);
  await load(page, 0);
  await load(page, 1);
  await expect(run(page)).toBeEnabled();
}

const run = (page: Page) => page.getByRole("button", { name: "Run fit" });
const stop = (page: Page) => page.getByRole("button", { name: "Stop" });
const reset = (page: Page) => page.getByRole("button", { name: "Reset" });
const heading = (page: Page) =>
  page
    .locator("div")
    .filter({ has: page.getByRole("heading", { level: 1 }) })
    .last();
const field = (page: Page, name: string) =>
  page.getByRole("textbox", { name, exact: true });
const slider = (page: Page, name: string) =>
  page.getByRole("slider", { name, exact: true });
const send = (page: Page, event: object) =>
  page.evaluate((value) => {
    window.fitTest.send(value);
  }, event);
const fitBodies = (page: Page) => page.evaluate(() => window.fitTest.bodies);
const aborted = (page: Page) => page.evaluate(() => window.fitTest.aborted);

const badge = (page: Page, text: string) =>
  page.locator('[data-slot="badge"]').filter({
    hasText: new RegExp(`^${text}$`),
  });

const RESULT = {
  parameters: { m_eff: 0.5, band_gap: 900, fermi_energy: -50 },
  status: "converged",
  iterations: 5,
  parameter_errors: {},
  parameter_status: {},
  at_bounds: [],
  known_issues: [],
};

async function startFit(page: Page) {
  await clickRun(page);
  await send(page, { type: "started" });
  await expect(stop(page)).toBeVisible();
}

test("Run says what it needs, and is enabled once it has that", async ({
  page,
}) => {
  await open(page);

  await expect(run(page)).toBeDisabled();
  await expect(fitBadges(page)).toHaveText("Missing data: S, ρ");

  await load(page, 0);
  await expect(fitBadges(page)).toHaveText("Missing data: ρ");
  await expect(run(page)).toBeDisabled();

  await load(page, 1);
  await expect(run(page)).toBeEnabled();
  await expect(page.getByText(/This fit mode needs/)).toHaveCount(0);

  await page.getByLabel("Lower bound, K").fill("300");
  await page.getByLabel("Lower bound, K").blur();
  await expect(run(page)).toBeDisabled();
  await expect(
    page.getByText("No points in the fit range for S, ρ."),
  ).toBeVisible();
});

test("a fit sends its start values and data, and the bounds it accepted", async ({
  page,
}) => {
  await openWithData(page);
  await field(page, "Eg").fill("0,05");
  await field(page, "Eg").blur();

  await clickRun(page);

  const bodies = await fitBodies(page);
  expect(bodies).toHaveLength(1);
  expect(bodies[0]?.fit_mode).toBe("dpb_s_rho");
  // 0,05 eV, in K.
  expect(bodies[0]?.start.band_gap).toBe(580.225906078);
  expect(Object.keys(bodies[0]?.measurements ?? {}).sort()).toEqual([
    "resistivity",
    "seebeck",
  ]);
  // The description's, accepted as shown (#260).
  expect(bodies[0]?.bounds).toMatchObject({
    band_gap: { lower: -3000, upper: 3000 },
  });
  expect(bodies[0]?.held).toBeUndefined();
});

const hold = (page: Page, name: string) =>
  page.getByRole("button", { name: `Hold ${name} at its value in a fit` });

test("a held parameter goes with the fit, stays editable, and its result says so", async ({
  page,
}) => {
  await openWithData(page);

  await hold(page, "Eg").click();

  await expect(hold(page, "Eg")).toHaveAttribute("aria-pressed", "true");
  await expect(badge(page, "held")).toHaveCount(1);
  // The value it holds is still the user's to set.
  await expect(field(page, "Eg")).toBeEditable();
  await field(page, "Eg").fill("0,05");
  await field(page, "Eg").blur();

  await startFit(page);
  const bodies = await fitBodies(page);
  expect(bodies[0]?.held).toEqual(["band_gap"]);
  expect(bodies[0]?.start.band_gap).toBe(580.225906078);
  await expect(hold(page, "Eg")).toBeDisabled();

  await send(page, {
    type: "done",
    result: {
      ...RESULT,
      parameters: { ...RESULT.parameters, band_gap: 580.225906078 },
      held: ["band_gap"],
    },
  });
  const row = page.getByRole("row").filter({ hasText: /^Eg/ });
  await expect(row).toContainText("held");

  // Releasing it is a new fit, so the result goes.
  await hold(page, "Eg").click();
  await expect(hold(page, "Eg")).toHaveAttribute("aria-pressed", "false");
  await expect(badge(page, "held")).toHaveCount(0);
});

test("with every fitted parameter held, Run says to release one", async ({
  page,
}) => {
  await openWithData(page);

  for (const name of ["m₂/m₁", "Eg", "EF", "A", "B"]) {
    await hold(page, name).click();
  }

  await expect(run(page)).toBeDisabled();
  await expect(
    page.getByText("Every fitted parameter is held. Release one to fit."),
  ).toBeVisible();

  await reset(page).click();
  await expect(run(page)).toBeEnabled();
  await expect(hold(page, "A")).toHaveAttribute("aria-pressed", "false");
});

test("an iterative fit: status, counter, moving values and Stop", async ({
  page,
}) => {
  await openWithData(page);
  await expect(fitBadges(page)).toHaveCount(0);

  await clickRun(page);
  await expect(page.getByText("Fitting… waiting in the queue")).toBeVisible();
  await expect(stop(page)).toBeVisible();
  await expect(run(page)).toHaveCount(0);

  await send(page, { type: "started" });
  await expect(badge(page, "Fitting…")).toBeVisible();

  await send(page, {
    type: "iteration",
    iteration: 1,
    parameters: { m_eff: 1.5, band_gap: 850 },
  });
  await expect(page.getByText("Fitting… iteration 1")).toBeVisible();
  await expect(field(page, "m₂/m₁")).toHaveValue("1,5");
  await expect(field(page, "Eg")).toHaveValue("0,07");
  await expect(field(page, "m₂/m₁")).toBeDisabled();
  await expect(slider(page, "Eg")).toHaveAttribute("data-disabled");

  await send(page, {
    type: "iteration",
    iteration: 2,
    parameters: { m_eff: 1.25, band_gap: 800 },
  });
  await expect(page.getByText("Fitting… iteration 2")).toBeVisible();

  await stop(page).click();

  // The badge, as the screen reader's line says the same.
  await expect(
    page.locator('[data-slot="badge"]').getByText("Stopped at iteration 2"),
  ).toBeVisible();
  expect(await aborted(page)).toBe(1);
  // Stop keeps the last parameters, and the controls are back.
  await expect(field(page, "m₂/m₁")).toHaveValue("1,25");
  await expect(field(page, "Eg")).toHaveValue("0,07");
  await expect(field(page, "Eg")).toBeEnabled();
  await expect(run(page)).toBeEnabled();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

/** Accepts the assumptions with a first fit, and stops it, so that Run then fits at once. */
async function acceptOnce(page: Page) {
  await clickRun(page);
  await stop(page).click();
  await expect(run(page)).toBeEnabled();
  expect(await aborted(page)).toBe(1);
}

test("a double click on Run does not stop the fit", async ({ page }) => {
  await openWithData(page);
  await acceptOnce(page);

  await run(page).dblclick();

  await expect(stop(page)).toBeVisible();
  expect(await aborted(page)).toBe(1);
  expect(await fitBodies(page)).toHaveLength(2);

  // A single click after that does stop it.
  await page.waitForTimeout(600);
  await stop(page).click();
  await expect(run(page)).toBeEnabled();
  expect(await aborted(page)).toBe(2);
});

test("a held key on Run does not stop the fit", async ({ page }) => {
  await openWithData(page);
  await acceptOnce(page);
  await run(page).focus();

  await page.keyboard.down("Enter");
  await expect(stop(page)).toBeVisible();
  await page.keyboard.down("Enter");
  await page.keyboard.down("Enter");
  await page.keyboard.up("Enter");

  await expect(stop(page)).toBeVisible();
  expect(await aborted(page)).toBe(1);
  expect(await fitBodies(page)).toHaveLength(2);
});

test("a press of Enter stops the fit", async ({ page }) => {
  await openWithData(page);
  await clickRun(page);
  await stop(page).focus();

  await page.keyboard.press("Enter");

  await expect(run(page)).toBeEnabled();
  expect(await aborted(page)).toBe(1);
});

test("Stop before any iteration keeps the start values", async ({ page }) => {
  await openWithData(page);
  await clickRun(page);

  await stop(page).click();

  await expect(badge(page, "Stopped")).toBeVisible();
  await expect(field(page, "Eg")).toHaveValue("0,09");
});

test("the curves follow the fit, and end on its values", async ({ page }) => {
  const bodies: { parameters: Record<string, number> }[] = [];
  await openWithData(page);
  await page.route("**/api/calc", (route) => {
    bodies.push(
      route.request().postDataJSON() as {
        parameters: Record<string, number>;
      },
    );
    return route.fulfill({ json: CALC });
  });
  await startFit(page);

  await send(page, {
    type: "iteration",
    iteration: 1,
    parameters: { m_eff: 1.5 },
  });
  await expect.poll(() => bodies.at(-1)?.parameters.m_eff).toBe(1.5);

  await send(page, { type: "done", result: RESULT });

  await expect(
    page
      .locator('[data-slot="badge"]')
      .getByText(
        "Stopped by its rule (each parameter changed by at most 10 % in the last iteration) in 5 iter.",
      ),
  ).toBeVisible();
  await expect.poll(() => bodies.at(-1)?.parameters.m_eff).toBe(0.5);
  await expect(field(page, "EF")).toHaveValue("0");
  await expect(run(page)).toBeEnabled();
});

test("a single-pass mode shows no counter", async ({ page }) => {
  await openWithData(page);
  await page.getByRole("radio", { name: "S", exact: true }).click();
  await startFit(page);
  await expect(badge(page, "Fitting…")).toBeVisible();

  await send(page, {
    type: "done",
    result: { ...RESULT, iterations: null },
  });

  await expect(badge(page, "Solver finished")).toBeVisible();
  await expect(page.getByText(/iter/)).toHaveCount(0);
});

test("reaching the limit says so, and keeps the values", async ({ page }) => {
  await openWithData(page);
  await startFit(page);

  await send(page, {
    type: "done",
    result: { ...RESULT, status: "iteration_limit" },
  });

  await expect(badge(page, "Iteration limit reached")).toBeVisible();
  await expect(field(page, "Eg")).toHaveValue("0,08");
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("a value that is not finite leaves the last one", async ({ page }) => {
  await openWithData(page);
  // Not the default, which a lost value would fall back to.
  await field(page, "m₂/m₁").fill("2");
  await field(page, "m₂/m₁").blur();
  await startFit(page);

  await send(page, {
    type: "iteration",
    iteration: 1,
    parameters: { m_eff: null, band_gap: 850 },
  });

  await expect(field(page, "Eg")).toHaveValue("0,07");
  await expect(field(page, "m₂/m₁")).toHaveValue("2");
});

test("a long value shows short, and stays exact", async ({ page }) => {
  await openWithData(page);
  const bodies: { parameters: Record<string, number> }[] = [];
  await page.route("**/api/calc", (route) => {
    bodies.push(
      route.request().postDataJSON() as { parameters: Record<string, number> },
    );
    return route.fulfill({ json: CALC });
  });
  await startFit(page);
  await send(page, {
    type: "done",
    result: { ...RESULT, parameters: { band_gap: 651.553903512 } },
  });
  await expect(field(page, "Eg")).toHaveValue("0,06");
  await expect(field(page, "Eg")).toHaveAttribute("title", "0,0561465712481");
  await expect
    .poll(() => bodies.at(-1)?.parameters.band_gap)
    .toBe(651.553903512);
  const count = bodies.length;

  // Typing what is shown is no change, so the exact value and the result stay. It is written
  // differently, as filling in the same text sends no input event.
  await field(page, "Eg").fill("0,060");
  await field(page, "Eg").blur();

  // Well past the debounce of up to 300 ms.
  await page.waitForTimeout(1000);
  expect(bodies).toHaveLength(count);
  await expect(
    page
      .locator('[data-slot="badge"]')
      .getByText(
        "Stopped by its rule (each parameter changed by at most 10 % in the last iteration) in 5 iter.",
      ),
  ).toBeVisible();
});

test("a value that a fit moves ends a refused number", async ({ page }) => {
  await openWithData(page);
  await field(page, "Eg").fill("9999");
  await field(page, "Eg").blur();
  await expect(page.getByRole("alert")).toBeVisible();
  await startFit(page);

  await send(page, {
    type: "iteration",
    iteration: 1,
    parameters: { band_gap: 850 },
  });

  await expect(field(page, "Eg")).toHaveValue("0,07");
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("a value beyond the control's range shows, with the slider at its end", async ({
  page,
}) => {
  await openWithData(page);
  await startFit(page);

  await send(page, {
    type: "done",
    result: { ...RESULT, parameters: { band_gap: 9000 } },
  });

  // 9000 K, beyond the slider's 3000 K.
  await expect(field(page, "Eg")).toHaveValue("0,78");
  await expect(slider(page, "Eg")).toHaveAttribute(
    "aria-valuenow",
    "0.25851999786435537",
  );
});

test("a fit that ends with no result says why", async ({ page }) => {
  await openWithData(page);
  await startFit(page);

  await send(page, {
    type: "done",
    result: {
      ...RESULT,
      status: "failed",
      iterations: null,
      message: "The start values do not fit the bounds.",
    },
  });

  await expect(page.getByRole("alert")).toContainText(
    "The start values do not fit the bounds.",
  );
  await expect(badge(page, "Failed")).toBeVisible();
  await expect(run(page)).toBeEnabled();
});

test("a failure event says so in our words, and a new run clears it", async ({
  page,
}) => {
  await openWithData(page);
  await startFit(page);

  await send(page, {
    type: "error",
    error: { code: "fit_timeout", message: "SECRET-VALUE", details: [] },
  });

  await expect(page.getByRole("alert")).toContainText("time limit");
  await expect(page.getByText("SECRET-VALUE")).toHaveCount(0);

  await clickRun(page);
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("a stream that ends by itself is a failure, not a Stop", async ({
  page,
}) => {
  await openWithData(page);
  await startFit(page);

  await page.evaluate(() => {
    window.fitTest.end();
  });

  await expect(page.getByRole("alert")).toContainText("connection was lost");
  await expect(page.getByText("Stopped")).toHaveCount(0);
});

test("a lost connection is a failure too", async ({ page }) => {
  await openWithData(page);
  await startFit(page);

  await page.evaluate(() => {
    window.fitTest.fail();
  });

  await expect(page.getByRole("alert")).toContainText("connection was lost");
});

test("a refusal says so, with nothing left running", async ({ page }) => {
  await openWithData(page);
  await page.evaluate(() => {
    window.fitTest.refuse = {
      status: 429,
      body: { code: "fit_queue_full", message: "SECRET-VALUE", details: [] },
    };
  });

  await clickRun(page);

  await expect(page.getByRole("alert")).toContainText("Too many fits");
  await expect(page.getByText("SECRET-VALUE")).toHaveCount(0);
  await expect(run(page)).toBeEnabled();
});

test("the limit of fits for one client says so", async ({ page }) => {
  await openWithData(page);
  await page.evaluate(() => {
    window.fitTest.refuse = {
      status: 429,
      body: { code: "client_fit_limit", message: "SECRET-VALUE", details: [] },
    };
  });

  await clickRun(page);

  await expect(page.getByRole("alert")).toContainText("too many fits running");
});

test("Reset goes back to the defaults, and to manual", async ({ page }) => {
  await openWithData(page);
  await field(page, "Eg").fill("0,05");
  await field(page, "Eg").blur();
  await field(page, "EF").fill("9999");
  await field(page, "EF").blur();
  await expect(page.getByRole("alert")).toBeVisible();

  await reset(page).click();

  await expect(field(page, "Eg")).toHaveValue("0,09");
  await expect(field(page, "EF")).toHaveValue("-0,01");
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(fitBadges(page)).toHaveCount(0);
});

test("Reset restores the defaults in view, which another fit mode then takes", async ({
  page,
}) => {
  await openWithData(page);
  await field(page, "Eg").fill("0,05");
  await field(page, "Eg").blur();
  await page.getByRole("radio", { name: "S", exact: true }).click();
  await expect(field(page, "Eg")).toHaveValue("0,05");

  await reset(page).click();
  await expect(field(page, "Eg")).toHaveValue("0,09");

  await page.getByRole("radio", { name: "S + ρ", exact: true }).click();
  await expect(field(page, "Eg")).toHaveValue("0,09");
});

test("Reset during a fit stops it", async ({ page }) => {
  await openWithData(page);
  await startFit(page);
  await send(page, {
    type: "iteration",
    iteration: 1,
    parameters: { band_gap: 850 },
  });
  await expect(field(page, "Eg")).toHaveValue("0,07");

  await reset(page).click();

  expect(await aborted(page)).toBe(1);
  await expect(field(page, "Eg")).toHaveValue("0,09");
  await expect(run(page)).toBeEnabled();
});

test("a change of what the fit is of stops it", async ({ page }) => {
  await openWithData(page);
  await startFit(page);

  await page.getByRole("combobox", { name: "Scattering" }).click();
  await page.getByRole("option", { name: /dis\)/ }).click();

  await expect(run(page)).toBeEnabled();
  expect(await aborted(page)).toBe(1);

  await startFit(page);
  await page.getByLabel("Upper bound, K").fill("700");
  await page.getByLabel("Upper bound, K").blur();
  await expect(run(page)).toBeEnabled();
  expect(await aborted(page)).toBe(2);

  await startFit(page);
  await openData(page);
  await page
    .getByRole("button", { name: /Remove/ })
    .first()
    .click();
  await expect(run(page)).toBeDisabled();
  expect(await aborted(page)).toBe(3);
});

test("its own values moving do not stop a fit", async ({ page }) => {
  await openWithData(page);
  await startFit(page);

  await send(page, {
    type: "iteration",
    iteration: 1,
    parameters: { band_gap: 850 },
  });

  await expect(field(page, "Eg")).toHaveValue("0,07");
  // Well past what a change of inputs would take to stop it.
  await page.waitForTimeout(800);
  expect(await aborted(page)).toBe(0);
  await expect(stop(page)).toBeVisible();
});

test("a fit goes on while another screen is open", async ({ page }) => {
  await openWithData(page);
  await startFit(page);

  await page.getByRole("link", { name: "Results", exact: true }).click();
  await send(page, {
    type: "iteration",
    iteration: 1,
    parameters: { band_gap: 850 },
  });
  await page.getByRole("link", { name: "Model fit" }).click();

  expect(await aborted(page)).toBe(0);
  await expect(page.getByText("Fitting… iteration 1")).toBeVisible();
  await expect(field(page, "Eg")).toHaveValue("0,07");

  await send(page, { type: "done", result: RESULT });
  await expect(
    page
      .locator('[data-slot="badge"]')
      .getByText(
        "Stopped by its rule (each parameter changed by at most 10 % in the last iteration) in 5 iter.",
      ),
  ).toBeVisible();
});

test("a move of a slider after a result goes back to manual", async ({
  page,
}) => {
  await openWithData(page);
  await startFit(page);
  await send(page, { type: "done", result: RESULT });
  await expect(
    page
      .locator('[data-slot="badge"]')
      .getByText(
        "Stopped by its rule (each parameter changed by at most 10 % in the last iteration) in 5 iter.",
      ),
  ).toBeVisible();

  await slider(page, "Eg").press("ArrowRight");

  await expect(fitBadges(page)).toHaveCount(0);
});

test("a screen reader hears the status, and not each iteration", async ({
  page,
}) => {
  await openWithData(page);
  await startFit(page);
  const status = page.getByRole("status").filter({ hasText: /^Fitting…$/ });
  await expect(status).toHaveCount(1);

  await send(page, {
    type: "iteration",
    iteration: 7,
    parameters: {},
  });

  await expect(page.getByText("Fitting… iteration 7")).toBeVisible();
  await expect(status).toHaveCount(1);
  await expect(heading(page)).toBeVisible();
});

test("method choice is explicit in browser requests", async ({ page }) => {
  await openWithData(page);
  const method = page.getByRole("combobox", { name: "Fitting method" });
  await expect(method).toHaveValue("verified-sequential-v2");
  await clickRun(page);
  await expect.poll(async () => (await fitBodies(page)).length).toBe(1);
  expect((await fitBodies(page))[0]).toMatchObject({
    algorithm: "verified-sequential-v2",
  });
  await stop(page).click();
  await method.selectOption("legacy-sequential-v1");
  await clickRun(page);
  await expect.poll(async () => (await fitBodies(page)).length).toBe(2);
  expect((await fitBodies(page))[1]).toMatchObject({
    algorithm: "legacy-sequential-v1",
  });
  await stop(page).click();
});
