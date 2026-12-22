import type { Page } from "@playwright/test";

import { bands } from "./support/bands";
import { fakeFit } from "./support/fake-fit";
import { CALC, serveModels } from "./support/models";
import { expect, test } from "./support/test";

/** #260: a fit runs only on bounds and valley multiplicities the researcher accepted. */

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

const open = async (page: Page) => {
  await fakeFit(page);
  await serveModels(page);
  await page.route("**/api/calc", (route) => route.fulfill({ json: CALC }));
  await page.route("**/api/parse", (route) => {
    const { expected } = route.request().postDataJSON() as {
      expected: string;
    };

    return route.fulfill({ json: PARSED(expected) });
  });
  await page.goto("/fit");
  await expect(page.getByRole("slider", { name: "EF" })).toBeVisible();
};

const load = async (page: Page, filled: number) => {
  await page
    .locator('input[type="file"]')
    .first()
    .setInputFiles({
      name: `f${String(filled)}.txt`,
      mimeType: "text/plain",
      buffer: Buffer.from("T x\n100 1\n"),
    });
  await expect(page.getByText(/^2 points/)).toHaveCount(filled + 1);
};

const run = (page: Page) =>
  page.getByRole("button", { name: "Run fit", exact: true });
const review = (page: Page) =>
  page.getByRole("dialog", { name: "Accept the fit assumptions" });
const accept = (page: Page) =>
  review(page).getByRole("button", { name: "Accept and run fit" });
const fitBodies = (page: Page) => page.evaluate(() => window.fitTest.bodies);
const end = (page: Page) =>
  page.evaluate(() => {
    window.fitTest.send({
      type: "done",
      result: {
        parameters: {},
        status: "failed",
        message: "x",
        parameter_errors: {},
        parameter_status: {},
        at_bounds: [],
        known_issues: [],
        held: [],
      },
    });
    window.fitTest.end();
  });

/** DPB S + ρ, the first state, with its data. */
const openWithData = async (page: Page) => {
  await open(page);
  await load(page, 0);
  await load(page, 1);
  await expect(run(page)).toBeEnabled();
};

test("Run fit first shows the bounds and N₁, N₂ as starting assumptions, and sends nothing", async ({
  page,
}) => {
  await openWithData(page);
  await expect(
    page.getByText(
      "Run fit first asks you to accept the bounds and multiplicities.",
    ),
  ).toHaveCount(0);

  await run(page).click();

  await expect(review(page)).toBeVisible();
  await expect(review(page)).toContainText("starting assumptions");
  await expect(
    review(page).getByRole("textbox", { name: "Eg, upper bound" }),
  ).toBeVisible();
  await expect(review(page).getByLabel("N₁")).toHaveValue("1");
  await expect(review(page).getByLabel("N₂")).toHaveValue("1");
  await expect(review(page)).not.toContainText(
    "Neither valid inputs nor a converged fit show that the model describes the sample.",
  );
  expect(await fitBodies(page)).toHaveLength(0);

  await review(page).getByRole("button", { name: "Cancel" }).click();
  await expect(review(page)).toBeHidden();
  expect(await fitBodies(page)).toHaveLength(0);
});

test("accepting the defaults sends every bound and N₁ = N₂ = 1, and a start edit does not ask again", async ({
  page,
}) => {
  await openWithData(page);

  await run(page).click();
  await accept(page).click();

  const [body] = await fitBodies(page);
  expect(Object.keys(body?.bounds ?? {}).sort()).toEqual(
    ["A", "B", "band_gap", "fermi_energy", "m_eff"].sort(),
  );
  expect(body).toMatchObject({
    bounds: { band_gap: { lower: -12000, upper: 12000 } },
    band_1_degeneracy: 1,
    band_2_degeneracy: 1,
  });
  await end(page);
  await expect(run(page)).toBeVisible();

  const eg = page.getByRole("textbox", { name: "Eg", exact: true });
  await eg.fill("0,05");
  await eg.blur();
  await run(page).click();

  await expect(review(page)).toBeHidden();
  expect(await fitBodies(page)).toHaveLength(2);
});

test("a custom DPB bound and N₂ entered in the review go with the fit", async ({
  page,
}) => {
  await openWithData(page);

  await run(page).click();
  const upper = review(page).getByRole("textbox", { name: "Eg, upper bound" });
  await upper.fill("0,2");
  await upper.blur();
  const n2 = review(page).getByLabel("N₂");
  await n2.fill("2");
  await n2.blur();
  await accept(page).click();

  const [body] = await fitBodies(page);
  // 0,2 eV, in K.
  expect(body?.bounds).toMatchObject({
    band_gap: { lower: -12000, upper: 2320.90362431 },
  });
  expect(body).toMatchObject({ band_1_degeneracy: 1, band_2_degeneracy: 2 });
});

test("a change of N₁ after acceptance asks again", async ({ page }) => {
  await openWithData(page);
  await run(page).click();
  await accept(page).click();
  await end(page);

  const n1 = page.getByLabel("N₁");
  await n1.fill("2");
  await n1.blur();
  await expect(
    page.getByText(
      "The bounds or multiplicities changed since they were accepted, so Run fit asks again.",
    ),
  ).toBeVisible();
  await run(page).click();

  await expect(review(page)).toBeVisible();
  expect(await fitBodies(page)).toHaveLength(1);
});

test("an SPB fit shows no valley multiplicities and sends none", async ({
  page,
}) => {
  await open(page);
  await bands(page, 1);
  await page.getByRole("radio", { name: "S", exact: true }).click();
  await load(page, 0);
  await expect(run(page)).toBeEnabled();

  await run(page).click();
  await expect(review(page)).toBeVisible();
  await expect(review(page).getByLabel("N₁")).toHaveCount(0);
  await accept(page).click();

  const [body] = await fitBodies(page);
  expect(Object.keys(body?.bounds ?? {})).toEqual(["fermi_energy"]);
  expect(body).not.toHaveProperty("band_1_degeneracy");
  expect(body).not.toHaveProperty("band_2_degeneracy");
});

test("the forward curves do not wait for the fit review", async ({ page }) => {
  const calc = page.waitForRequest("**/api/calc");
  await open(page);
  await load(page, 0);
  await load(page, 1);

  await calc;
  await expect(review(page)).toBeHidden();
  expect(await fitBodies(page)).toHaveLength(0);
});
