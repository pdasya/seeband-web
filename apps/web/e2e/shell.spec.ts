import { nextControlKey } from "./support/browsers";
import { serveModels } from "./support/models";
import { expect, test } from "./support/test";

test("the shared header has its styles, in the design's sizes", async ({
  page,
}) => {
  await page.goto("/fit");

  const look = await page.locator("header.sb-header").evaluate((header) => {
    const style = (selector: string) => {
      const element = header.querySelector(selector);

      if (element === null) {
        throw new Error(`No ${selector}`);
      }

      return getComputedStyle(element);
    };

    return {
      border: getComputedStyle(header).borderBottomColor,
      innerDisplay: style(".sb-header__inner").display,
      innerPadding: style(".sb-header__inner").padding,
      logo: style(".sb-header__logo").width,
      name: style(".sb-header__name").fontSize,
      stage: style(".sb-header__stage").fontSize,
      link: style(".sb-header__link").padding,
      current: style('[aria-current="page"]').backgroundColor,
    };
  });

  expect(look).toEqual({
    border: "rgb(228, 228, 231)",
    innerDisplay: "flex",
    innerPadding: "12px 24px",
    logo: "32px",
    name: "16px",
    stage: "12px",
    link: "6px 12px",
    current: "rgb(244, 244, 245)",
  });
});

test("links inside the app stay in the page, and the current one moves", async ({
  page,
}) => {
  await page.goto("/fit");
  await page.evaluate(() => {
    (window as unknown as { sameDocument: boolean }).sameDocument = true;
  });

  await page.getByRole("link", { name: "Results", exact: true }).click();

  await expect(page).toHaveURL(/\/results$/);
  await expect(
    page.getByRole("link", { name: "Results", exact: true }),
  ).toHaveAttribute("aria-current", "page");
  expect(
    await page.evaluate(
      () => (window as unknown as { sameDocument?: boolean }).sameDocument,
    ),
  ).toBe(true);
});

test("links to the public site leave the app", async ({ page }) => {
  await page.goto("/fit");

  await expect(
    page.getByRole("link", { name: "Overview", exact: true }),
  ).toHaveAttribute("href", "/");
  await expect(page.getByRole("link", { name: "Conventions" })).toHaveAttribute(
    "href",
    "/conventions/",
  );
  await expect(page.getByRole("link", { name: "Guide" })).toHaveAttribute(
    "href",
    "/guide/",
  );
});

test("the logo and the name lead to the overview, by mouse and by keyboard", async ({
  page,
  browserName,
}) => {
  await serveModels(page);
  // The overview belongs to the public site, which is not served here: a stand-in answers for it,
  // so that the test sees the browser go there without loading the app again.
  await page.route(
    (url) => url.pathname === "/",
    (route) =>
      route.fulfill({
        contentType: "text/html",
        body: "<!doctype html><title>Overview</title>",
      }),
  );
  await page.goto("/fit");
  const home = page.getByRole("link", { name: "SeeBand, overview" });

  await expect(home).toHaveAttribute("href", "/");
  // The stage badge is not part of the link.
  await expect(home).not.toContainText("prototype");
  await page.locator(".sb-header__name").click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page).toHaveTitle("Overview");

  // Next after the skip link, the first stop of the page.
  await page.goto("/fit");
  await page.getByRole("link", { name: "Skip to content" }).focus();
  await page.keyboard.press(nextControlKey(browserName));
  await expect(home).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveTitle("Overview");
});

test("every screen links the site's icons", async ({ page }) => {
  await page.goto("/fit");

  await expect(
    page.locator('link[rel="icon"][href="/favicon.svg"]'),
  ).toHaveCount(1);
  await expect(
    page.locator('link[rel="icon"][href="/favicon.ico"]'),
  ).toHaveCount(1);
  await expect(
    page.locator('link[rel="apple-touch-icon"][href="/apple-touch-icon.png"]'),
  ).toHaveCount(1);
});

test("there is no language switch while the app has one language", async ({
  page,
}) => {
  await page.goto("/fit");

  await expect(page.locator(".sb-header__languages")).toHaveCount(0);
});

test("a move to another screen starts at its top, with the header in view", async ({
  page,
}) => {
  // Low enough that the short screen of results can scroll too.
  await page.setViewportSize({ width: 1440, height: 260 });
  await serveModels(page);
  const link = (name: string) => page.getByRole("link", { name, exact: true });
  await page.goto("/results");

  await link("Model fit").click();
  await expect(page.getByRole("slider", { name: "EF" })).toBeVisible();
  // Focus goes to the screen, for a screen reader, without scrolling the header away.
  await expect(page.locator("main")).toBeFocused();
  expect(await page.evaluate(() => scrollY)).toBe(0);
  await expect(page.getByRole("banner")).toBeInViewport();

  // Nor does a new screen start where the last one was scrolled to. The click goes to the link
  // as it is, as Playwright would otherwise scroll it into view first.
  await page.evaluate(() => {
    scrollTo(0, 200);
  });
  await link("Results").evaluate((element) => {
    (element as HTMLElement).click();
  });
  await expect(page.getByRole("heading", { name: "Results" })).toBeVisible();
  expect(await page.evaluate(() => scrollY)).toBe(0);

  // Back keeps the place the browser gives it.
  await page.goBack();
  await expect(page.getByRole("slider", { name: "EF" })).toBeVisible();
  await expect.poll(() => page.evaluate(() => scrollY)).toBe(200);
});
