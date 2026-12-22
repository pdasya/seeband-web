import type { Page } from "@playwright/test";

import { expect, test } from "./support/test";

const FIXTURE = "/e2e/chart-fixture.html";
const POINTS = 9;

const openChart = async (page: Page) => {
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(error.message));
  page.on("console", (message) => {
    // A page with no icon gets a 404 for it from the browser.
    if (
      message.type() === "error" &&
      !message.location().url.endsWith("/favicon.ico")
    ) {
      problems.push(message.text());
    }
  });
  await page.goto(FIXTURE);
  await expect(page.locator(".main-svg").first()).toBeVisible();

  return problems;
};

// The curves are the traces with a line; the points, markers only, come before them. The fit range
// of 100 to 700 K splits each curve in two: its faded part beyond the range, then the fitted part.
const curveTrace = (page: Page, index: number) =>
  page
    .locator(".scatterlayer .trace")
    .filter({ has: page.locator("path.js-line") })
    .nth(index);

const modelPath = (page: Page) =>
  curveTrace(page, 1).locator("path.js-line").first();

test("draws curves, hollow markers, shading, a reference line and axes", async ({
  page,
}) => {
  const problems = await openChart(page);

  await expect(page.locator(".scatterlayer .trace")).toHaveCount(5);
  await expect(page.locator(".scatterlayer .points path")).toHaveCount(POINTS);

  const points = page.locator(".scatterlayer .points path");
  const look = await points.evaluateAll((elements) =>
    elements.map((element) => {
      const style = getComputedStyle(element);

      return { fill: style.fill, stroke: style.stroke };
    }),
  );
  expect(new Set(look.map((point) => point.fill))).toEqual(
    new Set(["rgb(255, 255, 255)"]),
  );
  // 50 K and 800 K lie outside the fit range of 100 to 700 K.
  expect(look.at(0)?.stroke).toBe("rgb(161, 161, 170)");
  expect(look.at(1)?.stroke).toBe("rgb(9, 9, 11)");
  expect(look.at(-1)?.stroke).toBe("rgb(161, 161, 170)");

  const shapes = await page
    .locator(".layer-below .shapelayer path")
    .evaluateAll((elements) =>
      elements.map((element) => getComputedStyle(element).fill),
    );
  expect(shapes).toEqual(["rgb(244, 244, 245)", "rgb(244, 244, 245)"]);
  await expect(page.locator(".annotation-text")).toHaveText("Band edge");
  await expect(page.locator(".xtitle")).toHaveText("T, K");
  await expect(page.locator(".ytitle")).toHaveText("S, µV/K");
  await expect(page.locator(".xtick text").first()).toHaveText("0");
  // The largest value is 121, so the axis ends on the next round tick above it.
  await expect(page.locator(".ytick text").last()).toHaveText("140");

  const font = await page
    .locator(".xtitle")
    .evaluate((element) => getComputedStyle(element).fontFamily);
  expect(font).toContain("Geist");
  expect(problems).toEqual([]);
});

test("a value that is not finite leaves a gap in its curve", async ({
  page,
}) => {
  await openChart(page);

  // The curve has 9 points, with null as the fourth, so its fitted part is drawn in two pieces.
  await expect(curveTrace(page, 1).locator("path.js-line")).toHaveCount(2);
  await expect(curveTrace(page, 3).locator("path.js-line")).toHaveCount(1);
});

test("beyond the fit range a curve is thinner and faded, in its own colour", async ({
  page,
}) => {
  await openChart(page);

  const look = (index: number) =>
    curveTrace(page, index).evaluate((element) => {
      const line = element.querySelector("path.js-line");

      return {
        opacity: getComputedStyle(element).opacity,
        width: line === null ? null : getComputedStyle(line).strokeWidth,
        stroke: line === null ? null : getComputedStyle(line).stroke,
      };
    });
  const outside = await look(0);
  const inside = await look(1);

  // 50 to 100 K and 700 to 800 K, each with its neighbour inside, so that the parts meet.
  await expect(curveTrace(page, 0).locator("path.js-line")).toHaveCount(2);
  expect(outside).toEqual({
    opacity: "0.4",
    width: "1.5px",
    stroke: inside.stroke,
  });
  expect(inside).toMatchObject({ opacity: "1", width: "2px" });
});

test("the second curve is dashed, with its own colour", async ({ page }) => {
  await openChart(page);

  const look = await curveTrace(page, 3)
    .locator("path.js-line")
    .first()
    .evaluate((element) => {
      const style = getComputedStyle(element);

      return { dash: style.strokeDasharray, stroke: style.stroke };
    });

  expect(look.dash).not.toBe("none");
  expect(look.stroke).toBe("rgb(234, 88, 12)");
});

test("the legend names each series, and there is no toggle of measurements", async ({
  page,
}) => {
  await openChart(page);
  const legend = page.locator("figure ul");
  await expect(legend).toContainText("Measurements");
  await expect(legend).toContainText("Band 2");
  await expect(page.getByRole("switch")).toHaveCount(0);
  await expect(page.locator(".scatterlayer .points path")).toHaveCount(POINTS);
});

test("new values update the same drawing rather than a new one", async ({
  page,
}) => {
  await openChart(page);
  const before = await modelPath(page).getAttribute("d");
  await page
    .locator(".main-svg")
    .first()
    .evaluate((element) => {
      element.setAttribute("data-same-drawing", "yes");
    });

  await page.getByRole("button", { name: "Move" }).click();

  await expect.poll(() => modelPath(page).getAttribute("d")).not.toBe(before);
  await expect(page.locator('.main-svg[data-same-drawing="yes"]')).toHaveCount(
    1,
  );
});

test("a screen reader gets the description, as the drawing is one image", async ({
  page,
}) => {
  await openChart(page);

  await expect(
    page.getByRole("img", { name: "Chart of S against temperature" }),
  ).toBeVisible();
});

test("the chart follows the width of its container", async ({ page }) => {
  await openChart(page);
  const widthAt = () =>
    page
      .locator(".main-svg")
      .first()
      .evaluate((element) => element.getBoundingClientRect().width);
  const wide = await widthAt();

  await page.locator("main").evaluate((element) => {
    (element as HTMLElement).style.width = "500px";
  });
  await page.evaluate(() => window.dispatchEvent(new Event("resize")));

  await expect.poll(widthAt).toBeLessThan(wide);
  await expect
    .poll(async () =>
      page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    )
    .toBe(true);
});

// The library, as built or as Vite prebundles it (plotly__js-…), not the app's load-plotly module.
const PLOTLY_LIBRARY = /plotly(\.|__)js(\/|_)lib(\/|_)core/;

test("an empty state downloads no Plotly", async ({ page }) => {
  const requests: string[] = [];
  page.on("request", (request) => requests.push(request.url()));

  await page.goto(`${FIXTURE}?empty`);

  await expect(page.getByText("No data yet")).toBeVisible();
  await expect(page.locator(".main-svg")).toHaveCount(0);
  expect(requests.filter((url) => PLOTLY_LIBRARY.test(url))).toEqual([]);
});

test("a failed download says so, and draws nothing", async ({ page }) => {
  await page.route(PLOTLY_LIBRARY, (route) => route.abort());

  await page.goto(FIXTURE);

  await expect(page.getByText("The chart could not load")).toBeVisible();
  await expect(page.locator(".main-svg")).toHaveCount(0);
});

test("a picture of the chart, to compare with the design", async ({ page }) => {
  await openChart(page);
  await page
    .locator("figure")
    .screenshot({ path: "test-results/chart.png", animations: "disabled" });
});

test("ticks with decimals show a comma", async ({ page }) => {
  await openChart(page);

  await page.evaluate(async () => {
    const path = "/src/shared/ui/transport-chart/load-plotly.ts";
    const { loadPlotly } = (await import(/* @vite-ignore */ path)) as {
      loadPlotly: () => Promise<{
        relayout: (element: Element, update: object) => Promise<unknown>;
      }>;
    };
    const plotly = await loadPlotly();
    const element = document.querySelector(".js-plotly-plot");

    if (element !== null) {
      await plotly.relayout(element, {
        "yaxis.range": [0, 0.5],
        "yaxis.dtick": 0.1,
      });
    }
  });

  await expect(page.locator(".ytick text").getByText("0,1")).toBeVisible();
  await expect(page.locator(".ytick text").getByText("0.1")).toHaveCount(0);
});
