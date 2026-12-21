import type { Page, Route } from "@playwright/test";

import { bands } from "./support/bands";
import { clickRun } from "./support/fake-fit";
import { CALC, keptStart, serveModels } from "./support/models";
import { expect, test } from "./support/test";

interface StartBody {
  model: string;
  fit_mode: string;
  start: Record<string, number>;
  held?: string[];
  measurements: Record<string, { temperature_k: number[]; values: number[] }>;
  hall_check?: { temperature_k: number[]; values: number[] };
}

const parsed = (quantity: string, values: number[]) => ({
  headers: ["T", "x"],
  column_count: 2,
  row_count: values.length,
  preview: [],
  preview_text: [],
  preview_si: [],
  mapping: [],
  measurements: {
    [quantity]: {
      temperature_k: [300, 500, 700],
      values,
      points: values.length,
      min_temperature_k: 300,
      max_temperature_k: 700,
    },
  },
  errors: [],
  warnings: [],
  warnings_omitted: 0,
  interpolated: {},
  interpolation_failed: [],
  interpolation_failure_reasons: {},
});

/** p-type S, which the answer below turns the default n-type start to. */
const SEEBECK = [1e-4, 1.5e-4, 2e-4];

const turned = (body: StartBody) => ({
  ...keptStart(body),
  values: { ...body.start, band_mass: -1, fermi_energy: -700 },
  source: "prefit",
  carrier_type: "p",
  carrier_type_from_s: true,
  chi2: 3,
  chi2_given: 3000,
});

const open = async (
  page: Page,
  answer: (route: Route, index: number) => Promise<void> = (route) =>
    route.fulfill({ json: turned(route.request().postDataJSON()) }),
  { spb = true }: { spb?: boolean } = {},
) => {
  await serveModels(page);
  const bodies: StartBody[] = [];
  await page.route("**/api/start", (route) => {
    bodies.push(route.request().postDataJSON() as StartBody);

    return answer(route, bodies.length - 1);
  });
  await page.route("**/api/parse", (route) => {
    const { expected } = route.request().postDataJSON() as {
      expected?: string;
    };
    const quantity = expected ?? "seebeck";

    return route.fulfill({
      json: parsed(
        quantity,
        quantity === "hall" ? [1e-7, 1.2e-7, 1.4e-7] : SEEBECK,
      ),
    });
  });
  await page.goto("/fit");
  await expect(page.getByRole("slider", { name: "EF" })).toBeVisible();

  if (spb) {
    await bands(page, 1);
  }

  return bodies;
};

const load = async (page: Page, quantity = "seebeck") => {
  await page
    .locator(`[data-file-slot="${quantity}"] input[type="file"]`)
    .setInputFiles({
      name: "s.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("T S\n300 1\n"),
    });
};

const button = (page: Page) =>
  page.getByRole("button", { name: "Initial guess" });
const field = (page: Page, name: string) =>
  page.getByRole("textbox", { name, exact: true });
const badge = (page: Page, text: string) =>
  page.locator('[data-slot="badge"]').filter({ hasText: text });
const choose = (page: Page, name: string) =>
  page.getByRole("radio", { name, exact: true }).click();

const hold = () => {
  let release: () => void = () => undefined;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });

  return { held, release: () => release() };
};

test("a new file of S applies start values from the data", async ({ page }) => {
  const bodies = await open(page);

  await load(page);

  await expect(field(page, "EF")).toHaveValue("-0,06");
  await expect(badge(page, "Initial guess · from the data")).toBeVisible();
  expect(bodies).toHaveLength(1);
  expect(bodies[0]).toMatchObject({
    model: "spb",
    algorithm: "fit-engine-v1",
    measurements: { seebeck: { values: SEEBECK } },
  });
});

test("the curve follows the values it applies", async ({ page }) => {
  const calcs: { parameters: Record<string, number> }[] = [];
  await open(page);
  await page.route("**/api/calc", (route) => {
    calcs.push(
      route.request().postDataJSON() as { parameters: Record<string, number> },
    );

    return route.fulfill({ json: CALC });
  });

  await load(page);

  await expect.poll(() => calcs.at(-1)?.parameters.fermi_energy).toBe(-700);
});

test("an automatic estimate holds a value the user typed, and keeps it", async ({
  page,
}) => {
  const bodies = await open(page, (route) => {
    const body = route.request().postDataJSON() as StartBody;

    return route.fulfill({
      json: { ...turned(body), values: { ...turned(body).values, A: 1 } },
    });
  });
  await choose(page, "S + ρ");
  await field(page, "A").fill("50000");
  await field(page, "A").blur();

  await load(page);
  await load(page, "resistivity");

  await expect.poll(() => bodies.at(-1)?.fit_mode).toBe("spb_s_rho");
  expect(bodies.at(-1)?.held).toContain("A");
  await expect(button(page)).toBeEnabled();
  await expect(field(page, "EF")).toHaveValue("-0,06");
  await expect(field(page, "A")).toHaveValue("50000");
});

test("the button estimates again, and replaces what the user typed", async ({
  page,
}) => {
  const bodies = await open(page);
  await load(page);
  await expect(field(page, "EF")).toHaveValue("-0,06");
  await field(page, "EF").fill("0,2");
  await field(page, "EF").blur();

  await button(page).click();

  await expect(field(page, "EF")).toHaveValue("-0,06");
  expect(bodies).toHaveLength(2);
  expect(bodies[1]?.held ?? []).not.toContain("fermi_energy");
});

test("edits after the file are kept, if the answer comes later", async ({
  page,
}) => {
  const gate = hold();
  await open(page, async (route) => {
    await gate.held;
    await route.fulfill({ json: turned(route.request().postDataJSON()) });
  });
  await load(page);

  await field(page, "EF").fill("0,2");
  await field(page, "EF").blur();
  gate.release();

  await expect(button(page)).toBeEnabled();
  await expect(field(page, "EF")).toHaveValue("0,2");
  await expect(badge(page, "Initial guess")).toHaveCount(0);
});

test("legacy DPB has no estimate, and the button says so", async ({ page }) => {
  const bodies = await open(page, undefined, { spb: false });

  await load(page);

  await expect(button(page)).toBeDisabled();
  await expect(button(page)).toHaveAttribute(
    "title",
    "Initial guess is not available for legacy DPB",
  );
  await page.waitForTimeout(300);
  expect(bodies).toHaveLength(0);
});

test("a failure keeps the values and says so, without the server's text", async ({
  page,
}) => {
  await open(page, (route) =>
    route.fulfill({
      status: 422,
      json: {
        code: "calculation_failed",
        message: "SECRET-VALUE",
        details: [],
      },
    }),
  );
  const before = await field(page, "EF").inputValue();

  await load(page);

  await expect(page.getByText("could not be calculated")).toBeVisible();
  await expect(page.getByText("SECRET-VALUE")).toHaveCount(0);
  await expect(field(page, "EF")).toHaveValue(before);
  await expect(button(page)).toBeEnabled();
});

test("a limit keeps the values and says so", async ({ page }) => {
  await open(page, (route) =>
    route.fulfill({
      status: 429,
      json: { code: "rate_limited", message: "SECRET-VALUE", details: [] },
    }),
  );
  const before = await field(page, "EF").inputValue();

  await load(page);

  await expect(page.getByText("Too many initial guesses")).toBeVisible();
  await expect(field(page, "EF")).toHaveValue(before);
});

test("a fit started while the answer is on its way keeps its values", async ({
  page,
}) => {
  const gate = hold();
  await open(page, async (route) => {
    await gate.held;
    await route
      .fulfill({ json: turned(route.request().postDataJSON()) })
      .catch(() => undefined);
  });
  // Never answers, so that the fit stays at its start.
  await page.route("**/api/fit", () => new Promise<void>(() => undefined));
  const before = await field(page, "EF").inputValue();
  await load(page);
  await choose(page, "S");
  await clickRun(page);
  await expect(page.getByRole("button", { name: "Stop" })).toBeVisible();

  gate.release();
  await page.waitForTimeout(300);
  await page.getByRole("button", { name: "Stop" }).click();

  await expect(field(page, "EF")).toHaveValue(before);
  await expect(badge(page, "Initial guess")).toHaveCount(0);
});

test("Reset goes back to the defaults, not to the estimate", async ({
  page,
}) => {
  await open(page);
  const before = await field(page, "EF").inputValue();
  await load(page);
  await expect(field(page, "EF")).toHaveValue("-0,06");

  await page.getByRole("button", { name: "Reset" }).click();

  await expect(field(page, "EF")).toHaveValue(before);
  await expect(badge(page, "Initial guess")).toHaveCount(0);
});

test("R_H against the carrier type from S offers a flip, which can be undone", async ({
  page,
}) => {
  const bodies = await open(page, (route) => {
    const body = route.request().postDataJSON() as StartBody;
    const hall = body.measurements.hall ?? body.hall_check;

    return route.fulfill({
      json: {
        ...turned(body),
        carrier_type: "n",
        hall_sign_conflict: (hall?.values[0] ?? 0) > 0,
      },
    });
  });
  await choose(page, "S + ρ + RH");
  await load(page);
  await load(page, "hall");

  await expect(page.getByText(/, S says n-type$/)).toBeVisible();
  await page.getByRole("button", { name: "Flip sign of R_H" }).click();

  await expect(page.getByText("Sign flipped")).toBeVisible();
  // The flipped values are a new load, so they are estimated again.
  await expect
    .poll(() => {
      const last = bodies.at(-1);

      return (last?.measurements.hall ?? last?.hall_check)?.values[0];
    })
    .toBe(-1e-7);
  await expect(page.getByText(/, S says n-type$/)).toHaveCount(0);

  await page.getByRole("button", { name: "Undo sign flip of R_H" }).click();
  await expect(page.getByText(/, S says n-type$/)).toBeVisible();
});
