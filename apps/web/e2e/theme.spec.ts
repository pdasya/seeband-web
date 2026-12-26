import type { Page } from "@playwright/test";

import { DEMO, serveModels } from "./support/models";
import { expect, test } from "./support/test";

const theme = (page: Page) =>
  page.evaluate(() => document.documentElement.className);
const trigger = (page: Page) => page.locator(".sb-header__theme-trigger");
const menu = (page: Page) => page.getByRole("group", { name: "Theme" });
const choice = (page: Page, name: string) =>
  menu(page).getByRole("button", { name, exact: true });

test.describe("with a dark system", () => {
  test.use({ colorScheme: "dark" });

  test("the page is dark before the app draws, and the button names the choice", async ({
    page,
  }) => {
    await serveModels(page);
    // The class is there from the script in <head>, before the app's own code.
    await page.route("**/src/app/entrypoint/main.tsx", (route) =>
      route.abort(),
    );
    await page.goto("/fit");

    expect(await theme(page)).toBe("dark");
    await page.unroute("**/src/app/entrypoint/main.tsx");
    await page.reload();
    await expect(trigger(page)).toHaveAccessibleName("Theme: System");
    await expect(trigger(page)).toHaveAttribute("aria-expanded", "false");
  });

  test("printing draws the charts light at once, and dark again after", async ({
    page,
  }) => {
    await serveModels(page);
    await page.route("**/api/demo", (route) => route.fulfill({ json: DEMO }));
    await page.goto("/fit?demo=1");
    const svg = page.locator(".main-svg").first();
    await expect(svg).toBeVisible();
    const dark = await svg.evaluate(
      (node) => getComputedStyle(node).backgroundColor,
    );

    // Read in the same task as the event, as printing does not wait for a frame.
    const printed = await svg.evaluate((node) => {
      window.dispatchEvent(new Event("beforeprint"));

      return getComputedStyle(node).backgroundColor;
    });

    expect(printed).toBe("rgb(255, 255, 255)");
    expect(dark).not.toBe(printed);
    await page.evaluate(() => window.dispatchEvent(new Event("afterprint")));
    await expect
      .poll(() =>
        svg.evaluate((node) => getComputedStyle(node).backgroundColor),
      )
      .toBe(dark);
  });
});

test("the button opens the menu, Escape closes it and gives the focus back", async ({
  page,
}) => {
  await serveModels(page);
  await page.goto("/fit");
  await trigger(page).focus();

  await page.keyboard.press("Enter");
  await expect(trigger(page)).toHaveAttribute("aria-expanded", "true");
  await expect(menu(page)).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(choice(page, "System")).toBeFocused();

  await page.keyboard.press("Escape");
  await expect(menu(page)).toBeHidden();
  await expect(trigger(page)).toBeFocused();
  await expect(trigger(page)).toHaveAttribute("aria-expanded", "false");
});

test("the pointer opens the menu, and Escape closes it where the pointer stays", async ({
  page,
}) => {
  await serveModels(page);
  await page.goto("/fit");

  await trigger(page).hover();
  await expect(menu(page)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(menu(page)).toBeHidden();
});

test("a choice applies at once, closes the menu, and is kept after a reload", async ({
  page,
}) => {
  await serveModels(page);
  await page.goto("/fit");
  expect(await theme(page)).toBe("light");

  await trigger(page).click();
  await choice(page, "Dark").click();

  expect(await theme(page)).toBe("dark");
  await expect(menu(page)).toBeHidden();
  await expect(trigger(page)).toHaveAccessibleName("Theme: Dark");
  // The closed menu is hidden, so its buttons are found by their data.
  await expect(page.locator('[data-theme-choice="dark"]')).toHaveAttribute(
    "aria-pressed",
    "true",
  );

  await page.reload();
  expect(await theme(page)).toBe("dark");
  await expect(trigger(page)).toHaveAccessibleName("Theme: Dark");
});
