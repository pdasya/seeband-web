import { bands, bandRow } from "./support/bands";
import { expect, test, type Page, type Route } from "@playwright/test";

import { fitBadges } from "./support/fitScreen";
import { serveModels, THREE_BAND_MODELS } from "./support/models";

async function open(page: Page) {
  await serveModels(page);
  await page.goto("/fit");
  await expect(bandRow(page, 2)).toBeVisible();
}

async function serveParse(page: Page, bodies: object[]) {
  await page.route("**/api/parse", (route: Route) => {
    bodies.push(route.request().postDataJSON() as object);
    return route.fulfill({
      json: {
        headers: ["T", "x"],
        column_count: 2,
        row_count: 3,
        preview: [],
        preview_si: [],
        mapping: [],
        measurements: {
          seebeck: {
            temperature_k: [100],
            values: [1],
            points: 1,
            min_temperature_k: 100,
            max_temperature_k: 100,
          },
        },
        errors: [],
        warnings: [],
        warnings_omitted: 0,
        interpolated: {},
        interpolation_failed: [],
        interpolation_failure_reasons: {},
      },
    });
  });
}

const mode = (page: Page, name: string) =>
  page.getByRole("radio", { name, exact: true });

test("starts as the design does, with options from the API", async ({
  page,
}) => {
  await open(page);

  await expect(bandRow(page, 2)).toBeVisible();
  await expect(bandRow(page, 3)).toHaveCount(0);
  await expect(page.getByText("DPB", { exact: true })).toBeVisible();
  // Legacy DPB has no explicit band types, so neither of its bands can be Kane.
  await expect(
    page
      .getByRole("radiogroup", { name: "Band 1 dispersion" })
      .getByRole("radio", { name: "Kane" }),
  ).toBeDisabled();
  await expect(
    page
      .getByRole("radiogroup", { name: "Band 1 dispersion" })
      .getByRole("radio", { name: "Parabolic" }),
  ).toBeChecked();
  // The chosen one looks chosen.
  const background = (name: string) =>
    page
      .getByRole("radiogroup", { name: "Band 1 dispersion" })
      .getByRole("radio", { name, exact: true })
      .evaluate((item) => getComputedStyle(item).backgroundColor);
  expect(await background("Parabolic")).not.toBe(await background("Kane"));
  expect(await background("Parabolic")).toBe(
    await mode(page, "S + ρ").evaluate(
      (item) => getComputedStyle(item).backgroundColor,
    ),
  );
  await expect(
    page.getByRole("combobox", { name: "Scattering" }),
  ).toContainText("Acoustic phonons");
  await expect(page.getByLabel("N₁")).toHaveValue("1");
  await expect(page.getByLabel("T min, K")).toHaveValue("50");
  await expect(page.getByLabel("T max, K")).toHaveValue("800");
});

test("SPB S + ρ + RH can be chosen after P4 and P12", async ({ page }) => {
  await open(page);

  await bands(page, 1);

  const hall = mode(page, "S + ρ + RH");
  await expect(hall).toBeEnabled();
  await hall.click();
  await expect(hall).toBeChecked();
  await expect(page.getByText(/fails on the desktop/)).toHaveCount(0);
});

test("DPB's S + ρ + RH can be chosen, with no such text", async ({ page }) => {
  await open(page);

  await mode(page, "S + ρ + RH").click();

  await expect(mode(page, "S + ρ + RH")).toBeChecked();
  await expect(page.getByText(/known error/)).toHaveCount(0);
});

test("S-only modes offer scattering and SPB has no degeneracy", async ({
  page,
}) => {
  await open(page);

  await mode(page, "S").click();
  await expect(
    page.getByRole("combobox", { name: "Scattering" }),
  ).toBeVisible();
  await expect(page.getByLabel("N₁")).toBeVisible();

  await bands(page, 1);
  await expect(page.getByLabel("N₁")).toHaveCount(0);
});

test("each model keeps its own choices", async ({ page }) => {
  await open(page);
  await mode(page, "S + ρ + RH").click();
  await page.getByRole("combobox", { name: "Scattering" }).click();
  await page.getByRole("option", { name: /Ionized impurities/ }).click();
  await page.getByLabel("N₂").fill("3");
  await page.getByLabel("N₂").blur();

  // Every model starts in S + ρ.
  await bands(page, 1);
  await expect(mode(page, "S + ρ")).toBeChecked();
  await mode(page, "S").click();

  await bands(page, 2);
  await expect(mode(page, "S + ρ + RH")).toBeChecked();
  await expect(
    page.getByRole("combobox", { name: "Scattering" }),
  ).toContainText("Ionized impurities");
  await expect(page.getByLabel("N₂")).toHaveValue("3");

  await bands(page, 1);
  await expect(mode(page, "S")).toBeChecked();
});

test("pressing the chosen option keeps it", async ({ page }) => {
  await open(page);

  await bands(page, 2);
  await mode(page, "S + ρ").click();

  await expect(bandRow(page, 2)).toBeVisible();
  await expect(mode(page, "S + ρ")).toBeChecked();
});

test("missing data are named for the mode, and go as data load", async ({
  page,
}) => {
  await page.route("**/api/parse", (route: Route) =>
    route.fulfill({
      json: {
        headers: ["T", "x"],
        column_count: 2,
        row_count: 3,
        preview: [],
        preview_si: [],
        mapping: [],
        measurements: {
          seebeck: {
            temperature_k: [100],
            values: [1],
            points: 1,
            min_temperature_k: 100,
            max_temperature_k: 100,
          },
        },
        errors: [],
        warnings: [],
        warnings_omitted: 0,
        interpolated: {},
        interpolation_failed: [],
        interpolation_failure_reasons: {},
      },
    }),
  );
  await open(page);
  // The fit panel names what is missing, and Model no longer repeats it.
  const note = fitBadges(page);
  await expect(page.getByRole("note")).toHaveCount(0);
  await expect(note).toHaveText("Missing data: S, ρ");

  await mode(page, "S + ρ + RH").click();
  await expect(note).toHaveText("Missing data: S, ρ, RH");

  await page
    .locator('input[type="file"]')
    .first()
    .setInputFiles({
      name: "s.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("T S\n100 1\n"),
    });
  await expect(note).toHaveText("Missing data: ρ, RH");

  await mode(page, "S").click();
  await expect(note).toHaveCount(0);
});

test("a range that holds reaches interpolation, and one that does not says so", async ({
  page,
}) => {
  const bodies: { interpolate?: object }[] = [];
  await serveParse(page, bodies);
  await open(page);
  await page
    .locator('input[type="file"]')
    .first()
    .setInputFiles({
      name: "s.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("T S\n100 1\n"),
    });
  await page.getByRole("switch", { name: "Interpolate data" }).click();
  await expect.poll(() => bodies.length).toBe(2);

  await page.getByLabel("T max, K").fill("600");
  await page.getByLabel("T max, K").blur();

  await expect
    .poll(() => bodies.at(-1)?.interpolate)
    .toEqual({ min_temperature_k: 50, max_temperature_k: 600 });

  const before = bodies.length;
  await page.getByLabel("T max, K").fill("10");
  await page.getByLabel("T max, K").press("Enter");
  await expect(page.getByRole("alert")).toContainText(
    "lower bound must be below the upper",
  );
  await page.waitForTimeout(500);
  expect(bodies).toHaveLength(before);
  await expect(page.getByText("Fit range 50–600 K")).toBeVisible();
});

for (const value of ["1", "3"]) {
  test(`a degeneracy of ${value} is kept`, async ({ page }) => {
    await open(page);

    await page.getByLabel("N₁").fill(value);
    await page.getByLabel("N₁").blur();

    await expect(page.getByLabel("N₁")).toHaveAttribute(
      "aria-invalid",
      "false",
    );
    await expect(page.getByRole("alert")).toHaveCount(0);

    await page.getByRole("link", { name: "Results", exact: true }).click();
    await page.getByRole("link", { name: "Model fit" }).click();
    await expect(page.getByLabel("N₁")).toHaveValue(value.replace(".", ","));
  });
}

for (const value of ["0", "-1", "0.5", "2.5", "", "abc"]) {
  test(`a degeneracy of "${value}" says so and stays out of the session`, async ({
    page,
  }) => {
    await open(page);
    await page.getByLabel("N₁").fill("2");
    await page.getByLabel("N₁").press("Enter");

    await page.getByLabel("N₁").fill(value);
    await page.getByLabel("N₁").blur();

    await expect(page.getByLabel("N₁")).toHaveAttribute("aria-invalid", "true");
    await expect(page.getByLabel("N₂")).toHaveAttribute(
      "aria-invalid",
      "false",
    );
    await expect(page.getByRole("alert")).toContainText(
      "must be positive integers",
    );

    await page.getByRole("link", { name: "Results", exact: true }).click();
    await page.getByRole("link", { name: "Model fit" }).click();
    await expect(page.getByLabel("N₁")).toHaveValue("2");
    await expect(page.getByRole("alert")).toHaveCount(0);
  });
}

test("typing a correction clears the message about a degeneracy", async ({
  page,
}) => {
  await open(page);
  await page.getByLabel("N₁").fill("0");
  await page.getByLabel("N₁").blur();
  await expect(page.getByRole("alert")).toBeVisible();

  await page.getByLabel("N₁").fill("3");

  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("the data panel shows numbers with a comma too", async ({ page }) => {
  await page.route("**/api/parse", (route: Route) =>
    route.fulfill({
      json: {
        headers: ["T", "x"],
        column_count: 2,
        row_count: 2,
        preview: [],
        preview_si: [],
        mapping: [],
        measurements: {
          seebeck: {
            temperature_k: [100.5, 200.5],
            values: [1, 2],
            points: 2,
            min_temperature_k: 100.5,
            max_temperature_k: 200.5,
          },
        },
        errors: [],
        warnings: [],
        warnings_omitted: 0,
        interpolated: {},
        interpolation_failed: [],
        interpolation_failure_reasons: {},
      },
    }),
  );
  await open(page);
  await page
    .locator('input[type="file"]')
    .first()
    .setInputFiles({
      name: "s.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("T S\n100.5 1\n200.5 2\n"),
    });
  await expect(
    page.getByText("2 points · 100,5–200,5 K", { exact: true }),
  ).toBeVisible();

  await page.getByLabel("T min, K").fill("50.5");
  await page.getByLabel("T min, K").blur();
  await page.getByRole("switch", { name: "Interpolate data" }).click();

  await expect(page.getByText("Fit range 50,5–800 K")).toBeVisible();
});

test("a fractional range is kept", async ({ page }) => {
  await open(page);

  await page.getByLabel("T min, K").fill("50.5");
  await page.getByLabel("T max, K").fill("600.25");
  await page.getByLabel("T max, K").blur();

  await expect(page.getByRole("alert")).toHaveCount(0);

  await page.getByRole("link", { name: "Results", exact: true }).click();
  await page.getByRole("link", { name: "Model fit" }).click();
  await expect(page.getByLabel("T min, K")).toHaveValue("50,5");
  await expect(page.getByLabel("T max, K")).toHaveValue("600,25");
});

test("a range being typed sends nothing until it is finished", async ({
  page,
}) => {
  const bodies: object[] = [];
  await serveParse(page, bodies);
  await open(page);
  await page
    .locator('input[type="file"]')
    .first()
    .setInputFiles({
      name: "s.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("T S\n100 1\n"),
    });
  await page.getByRole("switch", { name: "Interpolate data" }).click();
  await expect.poll(() => bodies.length).toBe(2);

  const upper = page.getByLabel("T max, K");
  await upper.clear();
  // On the way to 600, 6 is below the lower bound, and 60 is a valid range.
  await upper.pressSequentially("60");
  await page.waitForTimeout(500);
  expect(bodies).toHaveLength(2);
  await expect(page.getByRole("alert")).toHaveCount(0);

  await upper.pressSequentially("0");
  await upper.press("Enter");

  await expect.poll(() => bodies.length).toBe(3);
  await expect(page.getByText("Fit range 50–600 K")).toBeVisible();
});

test("leaving a field unchanged keeps a result, and changing one clears it", async ({
  page,
}) => {
  await open(page);
  const fitStatus = () =>
    page.evaluate(async () => {
      const path = "/src/session/store.ts";
      const { useSessionStore } = (await import(/* @vite-ignore */ path)) as {
        useSessionStore: { getState: () => { fit: { status: string } } };
      };
      return useSessionStore.getState().fit.status;
    });
  await page.evaluate(async () => {
    const path = "/src/session/store.ts";
    const { useSessionStore } = (await import(/* @vite-ignore */ path)) as {
      useSessionStore: {
        getState: () => {
          fitRequested: () => number;
          fitEvent: (run: number, event: object) => void;
        };
      };
    };
    const state = useSessionStore.getState();
    state.fitEvent(state.fitRequested(), {
      type: "done",
      result: {
        parameters: {},
        status: "converged",
        parameter_errors: {},
        parameter_status: {},
        at_bounds: [],
        known_issues: [],
      },
    });
  });
  expect(await fitStatus()).not.toBe("idle");

  for (const label of ["N₁", "N₂", "T min, K", "T max, K"]) {
    await page.getByLabel(label).focus();
    await page.getByLabel(label).press("Enter");
    await page.getByLabel(label).blur();
  }
  expect(await fitStatus()).not.toBe("idle");

  await page.getByLabel("N₁").fill("2");
  await page.getByLabel("N₁").blur();
  await expect.poll(fitStatus).toBe("idle");
});

test("the choices stay when moving to another screen and back", async ({
  page,
}) => {
  await open(page);
  await mode(page, "S").click();
  await page.getByLabel("T max, K").fill("700");

  await page.getByRole("link", { name: "Results", exact: true }).click();
  await page.getByRole("link", { name: "Model fit" }).click();

  await expect(mode(page, "S")).toBeChecked();
  await expect(page.getByLabel("T max, K")).toHaveValue("700");
});

test("descriptions that cannot load say so", async ({ page }) => {
  await page.route(/\/api\/models(?:\?.*)?$/, (route) =>
    route.fulfill({
      status: 400,
      json: { code: "x", message: "SECRET-VALUE", details: [] },
    }),
  );

  await page.goto("/fit");

  await expect(page.getByRole("alert")).toContainText("could not be loaded");
  await expect(page.getByText("SECRET-VALUE")).toHaveCount(0);
});

test("Parameters and Model stand in a row, of one size", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page);
  const box = (name: string) =>
    page
      .locator("section", { has: page.getByRole("heading", { name }) })
      .boundingBox();
  const parameters = await box("Parameters");
  const model = await box("Model");

  expect(model?.y).toBe(parameters?.y);
  expect(model?.x).toBeGreaterThan(parameters?.x ?? 0);
  expect(model?.width).toBeCloseTo(parameters?.width ?? 0, 0);
  expect(model?.height).toBeCloseTo(parameters?.height ?? 0, 0);
});

test("the band rows have no visible group label, and each choice keeps its name", async ({
  page,
}) => {
  await open(page);

  await expect(page.getByText("Bands", { exact: true })).toHaveCount(0);
  await expect(bandRow(page, 1)).toBeVisible();
  await expect(
    page.getByRole("radiogroup", { name: "Band 2 dispersion" }),
  ).toBeVisible();
  await expect(page.getByText("Fit mode", { exact: true })).toBeVisible();
});

test("mixed scattering and ionized impurities are separate choices in both models and S-only modes", async ({
  page,
}) => {
  await open(page);
  for (const count of [2, 1]) {
    await bands(page, count);
    await mode(page, "S").click();
    await page.getByRole("combobox", { name: "Scattering" }).click();
    await page
      .getByRole("option", { name: "Acoustic phonons + alloy disorder" })
      .click();
    await expect(
      page.getByRole("combobox", { name: "Scattering" }),
    ).toContainText("Acoustic phonons + alloy disorder");
    for (const name of ["A", "B", "C", "D"])
      await expect(
        page.getByRole("textbox", { name, exact: true }),
      ).toHaveCount(0);
    await page.getByRole("combobox", { name: "Scattering" }).click();
    await page.getByRole("option", { name: "Ionized impurities" }).click();
    await expect(
      page.getByRole("combobox", { name: "Scattering" }),
    ).toContainText("Ionized impurities");
  }
});

/** The registry's models, and three bands where they are asked for, as the API lists them. */
async function openWithThreeBands(page: Page) {
  await serveModels(page);
  await page.route(
    /\/api\/models\?parameterization=band_composition_v1$/,
    (route) => route.fulfill({ json: THREE_BAND_MODELS }),
  );
  await page.goto("/fit");
  await expect(bandRow(page, 2)).toBeVisible();
}

const checked = (page: Page, band: number, group: "type" | "dispersion") =>
  page
    .getByRole("radiogroup", { name: `Band ${String(band)} ${group}` })
    .getByRole("radio", { checked: true });
const card = (page: Page, band: number) =>
  page.getByRole("region", { name: `Band ${String(band)}`, exact: true });
const badge = (page: Page) =>
  page
    .locator("section")
    .filter({ has: page.getByRole("heading", { name: "Model" }) })
    .locator(".font-mono.rounded-full");

test("one card per band, and the badge names the model they make", async ({
  page,
}) => {
  await openWithThreeBands(page);
  for (const [count, name] of [
    [1, "SPB"],
    [2, "DPB"],
    [3, "TPB"],
  ] as const) {
    await bands(page, count);
    await expect(page.getByRole("region", { name: /^Band \d$/ })).toHaveCount(
      count,
    );
    await expect(badge(page)).toHaveText(name);
  }
  // Hover or focus says what it stands for, and a screen reader hears it as the description.
  await badge(page).hover();
  await expect(
    page.getByRole("tooltip").filter({ hasText: "Triple parabolic band" }),
  ).toBeVisible();
  await expect(badge(page)).toHaveAccessibleDescription(
    "Triple parabolic band",
  );
  // Three is the limit, and the button says why it does nothing.
  const add = page.getByRole("button", { name: "Add band" });
  await expect(add).toHaveAttribute("aria-disabled", "true");
  await add.hover();
  // A closing tooltip stays in the page while it fades, so each is found by its text.
  await expect(
    page.getByRole("tooltip").filter({ hasText: "at most 3 bands" }),
  ).toBeVisible();
  // A card's controls say its band's type and dispersion, not only its colour.
  await expect(checked(page, 2, "type")).toHaveAccessibleName("CB");
  await expect(checked(page, 3, "type")).toHaveAccessibleName("VB");
  await expect(checked(page, 3, "dispersion")).toHaveAccessibleName(
    "Parabolic",
  );
});

test("the last band cannot go, and says so", async ({ page }) => {
  await openWithThreeBands(page);
  await bands(page, 1);
  const remove = page.getByRole("button", { name: "Remove band 1" });
  await expect(remove).toHaveAttribute("aria-disabled", "true");
  await remove.focus();
  await expect(page.getByRole("tooltip")).toHaveText(
    "At least one band is required",
  );
  await remove.press("Enter");
  await expect(card(page, 1)).toBeVisible();
});

test("Kane adds its gap to Parameters, and Par. takes it away", async ({
  page,
}) => {
  await openWithThreeBands(page);
  await bands(page, 1);
  const gap = page.getByRole("textbox", { name: "EK", exact: true });
  await expect(gap).toHaveCount(0);
  // By keyboard: focus the Kane option and press Space.
  const kane = page
    .getByRole("radiogroup", { name: "Band 1 dispersion" })
    .getByRole("radio", { name: "Kane" });
  await kane.focus();
  await kane.press("Space");
  await expect(badge(page)).toHaveText("SKB");
  await badge(page).hover();
  await expect(page.getByRole("tooltip")).toHaveText("Single Kane band");
  await expect(gap).toBeVisible();

  await page
    .getByRole("radiogroup", { name: "Band 1 dispersion" })
    .getByRole("radio", { name: "Parabolic" })
    .click();
  await expect(gap).toHaveCount(0);
});

test("N steps with − and + between 1 and 64", async ({ page }) => {
  await openWithThreeBands(page);
  await bands(page, 3);
  const less = page.getByRole("button", { name: "Decrease N of band 2" });
  const more = page.getByRole("button", { name: "Increase N of band 2" });
  await expect(less).toBeDisabled();
  await more.press("Enter");
  await more.click();
  const valleys = card(page, 2).getByRole("textbox", { name: "N₂" });
  await expect(valleys).toHaveValue("3");
  await less.click();
  await expect(valleys).toHaveValue("2");
});

test("the fit range's ends on a chart set it, and follow its fields", async ({
  page,
}) => {
  await open(page);
  const end = page.getByRole("slider", { name: "Fit range end, K" }).first();
  const start = page
    .getByRole("slider", { name: "Fit range start, K" })
    .first();
  await expect(end).toHaveAttribute("aria-valuenow", "800");

  // Dragged left, the end sets T max where it is let go.
  const box = await end.boundingBox();
  if (box === null) throw new Error("no handle");
  const y = box.y + box.height / 2;
  await page.mouse.move(box.x + box.width / 2, y);
  await page.mouse.down();
  await page.mouse.move(box.x - 80, y, { steps: 8 });
  await page.mouse.up();
  const max = Number(await page.getByLabel("T max, K").inputValue());
  expect(max).toBeLessThan(800);
  expect(max).toBeGreaterThan(50);

  // By keyboard: 10 K a step, 50 K with Shift.
  await start.focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Shift+ArrowRight");
  await expect(page.getByLabel("T min, K")).toHaveValue("110");

  // A range typed in the Model block moves the ends.
  await page.getByLabel("T max, K").fill("600");
  await page.getByLabel("T max, K").press("Enter");
  await expect(end).toHaveAttribute("aria-valuenow", "600");
});
