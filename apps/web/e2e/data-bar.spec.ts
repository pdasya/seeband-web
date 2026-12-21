import type { Page } from "@playwright/test";

import { serveModels } from "./support/models";
import { expect, test } from "./support/test";

const parsedFor = (quantity: string, points = 2) => ({
  headers: ["T", "x"],
  column_count: 2,
  row_count: points,
  preview: [],
  preview_si: [],
  mapping: [],
  measurements: {
    [quantity]: {
      temperature_k: Array.from({ length: points }, (_, at) => 100 + at),
      values: Array.from({ length: points }, () => 1e-5),
      points,
      min_temperature_k: 100,
      max_temperature_k: 100 + points - 1,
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
  await serveModels(page);
  await page.route("**/api/parse", (route) => {
    const { expected } = route.request().postDataJSON() as {
      expected: string;
    };

    return route.fulfill({
      json: parsedFor(expected, expected === "seebeck" ? 31 : 12),
    });
  });
  await page.goto("/fit");
  await expect(page.getByRole("slider", { name: "EF" })).toBeVisible();
};

const load = async (page: Page, quantity: string, name: string) => {
  await page
    .locator(`[data-file-slot="${quantity}"] input[type="file"]`)
    .setInputFiles({
      name,
      mimeType: "text/plain",
      buffer: Buffer.from("T x\n100 1\n"),
    });
};

const heading = (page: Page) => page.getByRole("heading", { name: "Data" });
const summary = (page: Page) => page.getByRole("region", { name: "Data" });
const details = (page: Page) => page.getByRole("button", { name: "Show" });
const hide = (page: Page) => page.getByRole("button", { name: "Hide" });

const loadSAndRho = async (page: Page) => {
  await page.getByRole("radio", { name: "S + ρ", exact: true }).click();
  await load(page, "seebeck", "seebeck.txt");
  await expect(page.getByText(/^31 points/)).toBeVisible();
  await load(page, "resistivity", "rho.txt");
};

test("the data stay open once the fit mode has all it needs, and Hide folds them into one line", async ({
  page,
}) => {
  await open(page);
  await loadSAndRho(page);
  await expect(page.getByText(/^12 points/)).toBeVisible();
  await page.waitForTimeout(300);
  await expect(heading(page)).toBeVisible();
  await expect(hide(page)).toHaveAttribute("aria-expanded", "true");

  await hide(page).click();

  await expect(heading(page)).toBeHidden();
  await expect(summary(page)).toContainText("Data");
  await expect(summary(page).getByRole("listitem")).toHaveText([
    "S · 31 pts",
    "ρ · 12 pts",
    "RH · missing",
  ]);
  await expect(details(page)).toHaveAttribute("aria-expanded", "false");
});

test("Details opens the data with what they hold, and Hide folds them", async ({
  page,
}) => {
  await open(page);
  await loadSAndRho(page);
  await hide(page).click();

  await details(page).click();
  await expect(heading(page)).toBeVisible();
  await expect(page.locator("[data-file-slot]").nth(0)).toContainText(
    "seebeck.txt",
  );
  await expect(hide(page)).toHaveAttribute("aria-expanded", "true");
  await expect(hide(page)).toBeFocused();

  await hide(page).click();
  await expect(heading(page)).toBeHidden();
  await expect(details(page)).toBeVisible();
  await expect(details(page)).toBeFocused();

  // The keyboard goes the same way.
  await page.keyboard.press("Enter");
  await expect(hide(page)).toBeFocused();
});

test("the data open again once the fit mode needs more", async ({ page }) => {
  await open(page);
  await loadSAndRho(page);
  await hide(page).click();
  await expect(heading(page)).toBeHidden();

  await page.getByRole("radio", { name: "S + ρ + RH", exact: true }).click();
  await expect(heading(page)).toBeVisible();
  await expect(summary(page).getByText("Data loaded")).toHaveCount(0);
});

test("the data stay open while they lack some", async ({ page }) => {
  await open(page);
  await page.getByRole("radio", { name: "S + ρ", exact: true }).click();
  await load(page, "seebeck", "seebeck.txt");
  await expect(page.getByText(/^31 points/)).toBeVisible();

  await expect(heading(page)).toBeVisible();
  await expect(details(page)).toHaveCount(0);
});

test("a single file stays open, as its mapping is what a user checks", async ({
  page,
}) => {
  await open(page);
  await page.getByRole("tab", { name: "One table" }).click();
  await page.unroute("**/api/parse");
  await page.route("**/api/parse", (route) =>
    route.fulfill({
      json: {
        ...parsedFor("seebeck", 3),
        measurements: {
          ...parsedFor("seebeck", 3).measurements,
          ...parsedFor("resistivity", 3).measurements,
          ...parsedFor("hall", 3).measurements,
        },
      },
    }),
  );
  await page.locator('input[type="file"]').setInputFiles({
    name: "all.csv",
    mimeType: "text/plain",
    buffer: Buffer.from("T,S,rho,R_H\n100,1,1,1\n"),
  });

  await expect(page.locator('[data-file-slot="table"]')).toContainText(
    "all.csv",
  );
  await expect(heading(page)).toBeVisible();
  await expect(details(page)).toHaveCount(0);
});

test("the block stays open or folded as it was left, after a reload", async ({
  page,
}) => {
  await serveModels(page);
  await page.goto("/fit");
  await hide(page).click();
  await expect(heading(page)).toBeHidden();
  await expect(summary(page)).toBeVisible();

  await page.reload();
  await expect(summary(page)).toBeVisible();
  await expect(heading(page)).toBeHidden();
  // Open session stays in the folded row.
  await expect(
    summary(page).getByRole("button", { name: "Open session" }),
  ).toBeVisible();

  await details(page).click();
  await page.reload();
  await expect(heading(page)).toBeVisible();
});
