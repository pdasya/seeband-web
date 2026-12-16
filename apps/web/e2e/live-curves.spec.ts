import { expect, test, type Page, type Route } from "@playwright/test";
import { chart } from "./support/fitScreen";

import { CALC, serveModels } from "./support/models";

interface CalcBody {
  model: string;
  fit_mode: string;
  scattering: string | null;
  parameters: Record<string, number>;
  min_temperature_k: number;
  max_temperature_k: number;
  extrapolated: boolean;
  measurements: Record<string, { temperature_k: number[]; values: number[] }>;
}

const PARSED = {
  headers: ["T", "x"],
  column_count: 2,
  row_count: 3,
  preview: [],
  preview_si: [],
  mapping: [],
  measurements: {
    seebeck: {
      temperature_k: [40, 100, 900],
      values: [1e-4, 2e-4, 3e-4],
      points: 3,
      min_temperature_k: 40,
      max_temperature_k: 900,
    },
  },
  errors: [],
  warnings: [],
  warnings_omitted: 0,
  interpolated: {},
  interpolation_failed: [],
  interpolation_failure_reasons: {},
};

const withRmse = (value: number | null) => ({
  ...CALC,
  rmse: { seebeck: { value, unit: "uV/K" } },
});

async function open(
  page: Page,
  { calc }: { calc?: (route: Route) => Promise<void> } = {},
) {
  await serveModels(page);
  await page.route("**/api/parse", (route) => route.fulfill({ json: PARSED }));
  if (calc !== undefined) {
    await page.route("**/api/calc", calc);
  }
  await page.goto("/fit");
  await expect(page.getByRole("slider", { name: "EF" })).toBeVisible();
  // The model previews before data load. Its answer is in once the line is drawn, so a request
  // that collect() sees later is never that preview, whatever the runner's speed.
  if (calc === undefined) {
    await expect(modelLine(page)).toBeVisible();
  }
}

async function load(page: Page) {
  await page
    .locator('input[type="file"]')
    .first()
    .setInputFiles({
      name: "s.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("T S\n100 1\n"),
    });
}

/** Every calc request, answered by `answer`, in order. */
async function collect(
  page: Page,
  answer: (route: Route, index: number) => Promise<void> = (route) =>
    route.fulfill({ json: CALC }),
  { fromData = false }: { fromData?: boolean } = {},
) {
  const bodies: CalcBody[] = [];
  await page.route("**/api/calc", (route) => {
    const body = route.request().postDataJSON() as CalcBody;
    // The tests stay in modes without RH, where the RH chart asks S + ρ + RH for RH of the current
    // values. That request is answered, and is not one of those that these tests count.
    if (body.fit_mode.endsWith("_s_rho_rh")) {
      return route.fulfill({ json: CALC });
    }
    // The model previews before data load. A test of what data ask for starts at their request.
    if (
      fromData &&
      bodies.length === 0 &&
      Object.keys(body.measurements ?? {}).length === 0
    ) {
      return route.fulfill({ json: CALC });
    }
    bodies.push(body);
    return answer(route, bodies.length - 1);
  });
  return bodies;
}

const eg = (page: Page) =>
  page.getByRole("slider", { name: "Eg", exact: true });
const modelLine = (page: Page) =>
  page.locator(".scatterlayer .trace path.js-line").first();

test("model curves update without data while fitting stays data-gated", async ({
  page,
}) => {
  await open(page);
  await expect(modelLine(page)).toBeVisible();
  const bodies = await collect(page);

  await eg(page).press("ArrowRight");
  await page.waitForTimeout(500);

  await expect.poll(() => bodies.length).toBe(1);
  expect(bodies[0]?.measurements).toEqual({});
  await expect(modelLine(page)).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Run fit", exact: true }),
  ).toBeDisabled();
  await expect(
    page.getByText("The RMSE appears here once measurements are loaded."),
  ).toBeVisible();
});

test("loaded data ask for a whole request, and draw the curve", async ({
  page,
}) => {
  await open(page);
  const bodies = await collect(
    page,
    (route) => route.fulfill({ json: withRmse(108.43545) }),
    { fromData: true },
  );

  await load(page);

  await expect.poll(() => bodies.length).toBe(1);
  expect(bodies[0]).toMatchObject({
    model: "dpb",
    fit_mode: "dpb_s_rho",
    scattering: "acPh",
    // The curve runs from 1 K to the last measured T, here 900 K, past the fit range of 50 to
    // 800 K, with at least the default 50 points in that range.
    min_temperature_k: 1,
    max_temperature_k: 900,
    points: 60,
    band_1_degeneracy: 1,
    band_2_degeneracy: 1,
    extrapolated: false,
  });
  // Every parameter of the mode, also those of other scattering types.
  expect(Object.keys(bodies[0]?.parameters ?? {}).sort()).toEqual(
    ["A", "B", "C", "D", "F", "G", "band_gap", "fermi_energy", "m_eff"].sort(),
  );
  // Only points in the fit range, in V/K.
  expect(bodies[0]?.measurements).toEqual({
    seebeck: { temperature_k: [100], values: [2e-4] },
  });

  await expect(
    page.getByRole("listitem").filter({ hasText: /^Model$/ }),
  ).toBeVisible();
  await expect(modelLine(page)).toBeVisible();
  await expect(page.getByText("RMSE, S")).toBeVisible();
  await expect(page.getByText("108,4 µV/K", { exact: true })).toBeVisible();
  await expect(chart(page).getByRole("alert")).toHaveCount(0);
});

test("S-only sends its selected scattering", async ({ page }) => {
  await open(page);
  const bodies = await collect(page);
  await load(page);
  await expect.poll(() => bodies.length).toBe(1);

  await page.getByRole("radio", { name: "S", exact: true }).click();

  await expect.poll(() => bodies.at(-1)?.fit_mode).toBe("dpb_s");
  expect(bodies.at(-1)?.scattering).toBe("acPh");
});

test("rapid moves do not queue up: one request at a time, then the latest", async ({
  page,
}) => {
  await open(page);
  let release: () => void = () => undefined;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  let running = 0;
  let mostRunning = 0;
  const bodies = await collect(page, async (route, index) => {
    running += 1;
    mostRunning = Math.max(mostRunning, running);
    if (index === 0) {
      await held;
    }
    running -= 1;
    await route.fulfill({ json: CALC });
  });
  await load(page);
  await expect.poll(() => bodies.length).toBe(1);

  // Fewer than the 17 steps to the end of the range, so that the latest value is the last move's.
  for (let move = 0; move < 10; move += 1) {
    await eg(page).press("ArrowRight");
  }
  await page.waitForTimeout(500);
  expect(bodies).toHaveLength(1);

  release();

  await expect.poll(() => bodies.length).toBe(2);
  // 10 steps of 0,01 eV from 1000 K.
  expect(bodies[1]?.parameters.band_gap).toBe(2160.45181216);
  await page.waitForTimeout(500);
  expect(bodies).toHaveLength(2);
  expect(mostRunning).toBe(1);
});

test("a long drag still updates the curve on its way", async ({ page }) => {
  await open(page);
  const bodies = await collect(page);
  await load(page);
  await expect.poll(() => bodies.length).toBe(1);
  const before = bodies.length;

  // Never resting for the debounce, for about a second.
  for (let move = 0; move < 20; move += 1) {
    await eg(page).press("ArrowRight");
    await page.waitForTimeout(50);
  }

  expect(bodies.length - before).toBeGreaterThanOrEqual(2);
});

test("answers come in order, and a change aborts nothing", async ({ page }) => {
  await open(page);
  let releaseFirst: () => void = () => undefined;
  const firstHeld = new Promise<void>((resolve) => {
    releaseFirst = resolve;
  });
  const aborted: string[] = [];
  page.on("requestfailed", (request) => {
    if (request.url().endsWith("/api/calc")) {
      aborted.push(request.failure()?.errorText ?? "");
    }
  });
  const bodies = await collect(page, async (route, index) => {
    if (index === 0) {
      await firstHeld;
      await route.fulfill({ json: withRmse(111) });
    } else {
      await route.fulfill({ json: withRmse(222) });
    }
  });
  await load(page);
  await expect.poll(() => bodies.length).toBe(1);

  await eg(page).press("ArrowRight");
  await page.waitForTimeout(400);
  expect(bodies).toHaveLength(1);

  releaseFirst();

  await expect(page.getByText("222 µV/K", { exact: true })).toBeVisible();
  await page.waitForTimeout(200);
  await expect(page.getByText("222 µV/K", { exact: true })).toBeVisible();
  expect(bodies).toHaveLength(2);
  expect(aborted).toEqual([]);
});

test("the last curve stays while waiting, with an indicator only after a delay", async ({
  page,
}) => {
  await open(page);
  let release: () => void = () => undefined;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const bodies = await collect(page, async (route, index) => {
    if (index > 0) {
      await held;
    }
    await route.fulfill({ json: withRmse(index === 0 ? 111 : 222) });
  });
  await load(page);
  await expect(page.getByText("111 µV/K", { exact: true })).toBeVisible();
  await expect(chart(page).getByText("Updating…")).toHaveCount(0);

  await eg(page).press("ArrowRight");
  await expect.poll(() => bodies.length).toBe(2);

  await expect(chart(page).getByText("Updating…")).toBeVisible();
  await expect(modelLine(page)).toBeVisible();
  await expect(page.getByText("111 µV/K", { exact: true })).toBeVisible();

  release();
  await expect(page.getByText("222 µV/K", { exact: true })).toBeVisible();
  await expect(chart(page).getByText("Updating…")).toHaveCount(0);
});

test("a quick answer shows no indicator at all", async ({ page }) => {
  // The page's clock is held, so that "quick" is a time on that clock, not on a loaded CI runner:
  // with real time, a slow runner could take the indicator's delay to send and answer a request.
  await page.clock.install();
  await open(page);
  const bodies = await collect(
    page,
    async (route, index) => {
      await new Promise((resolve) => setTimeout(resolve, index === 0 ? 0 : 50));
      await route.fulfill({ json: withRmse(111 + index) });
    },
    { fromData: true },
  );
  await load(page);
  await expect(page.getByText("111 µV/K", { exact: true })).toBeVisible();
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1_000));
  await page.evaluate(() => {
    const seen: string[] = [];
    Object.assign(window, { seenStatuses: seen });
    new MutationObserver(() => {
      seen.push(document.body.innerText);
    }).observe(document.body, {
      subtree: true,
      childList: true,
      characterData: true,
    });
  });

  await eg(page).press("ArrowRight");
  // Past the debounce and its longest wait, and well short of the indicator's delay of 600 ms.
  await page.clock.runFor(300);

  await expect(page.getByText("112 µV/K", { exact: true })).toBeVisible();
  // Well past the indicator's delay, which an answered request no longer waits for.
  await page.clock.runFor(2_000);
  expect(bodies).toHaveLength(2);
  const seen = await page.evaluate(
    () => (window as unknown as { seenStatuses: string[] }).seenStatuses,
  );
  expect(seen.some((text) => text.includes("Updating…"))).toBe(false);
  await expect(chart(page).getByText("Updating…")).toHaveCount(0);
});

test("an error keeps the chart, says so without the server's text, and passes", async ({
  page,
}) => {
  await open(page);
  await collect(page, (route, index) =>
    index === 1
      ? route.fulfill({
          status: 422,
          json: {
            code: "calculation_failed",
            message: "SECRET-VALUE",
            details: [],
          },
        })
      : route.fulfill({ json: withRmse(111 + index) }),
  );
  await load(page);
  await expect(page.getByText("111 µV/K", { exact: true })).toBeVisible();

  await eg(page).press("ArrowRight");

  await expect(chart(page).getByRole("alert")).toContainText(
    "no result for these parameters",
  );
  await expect(chart(page).getByRole("alert")).toContainText(
    "last curve stays",
  );
  await expect(page.getByText("SECRET-VALUE")).toHaveCount(0);
  await expect(modelLine(page)).toBeVisible();
  await expect(page.getByText("111 µV/K", { exact: true })).toBeVisible();

  await eg(page).press("ArrowRight");

  await expect(page.getByText("113 µV/K", { exact: true })).toBeVisible();
  await expect(chart(page).getByRole("alert")).toHaveCount(0);
});

test("a server failure and no network say so", async ({ page }) => {
  // Every request fails from the start, the preview's too, so there is no curve yet.
  let offline = false;
  await open(page, {
    calc: (route) =>
      offline
        ? route.abort("connectionrefused")
        : route.fulfill({
            status: 503,
            json: {
              code: "calculation_unavailable",
              message: "x",
              details: [],
            },
          }),
  });
  await load(page);

  await expect(chart(page).getByRole("alert")).toContainText("not responding");
  // With no curve yet, nothing is said about the last one.
  await expect(chart(page).getByRole("alert")).not.toContainText("last curve");

  offline = true;
  await eg(page).press("ArrowRight");
  await expect(chart(page).getByRole("alert")).toContainText(
    "could not be reached",
  );
});

test("a limit with Retry-After tries again by itself", async ({ page }) => {
  await open(page);
  const bodies = await collect(page, (route, index) =>
    index === 0
      ? route.fulfill({
          status: 429,
          headers: { "Retry-After": "1" },
          json: { code: "rate_limited", message: "x", details: [] },
        })
      : route.fulfill({ json: withRmse(111) }),
  );
  await load(page);

  await expect(chart(page).getByRole("alert")).toContainText(
    "Trying again shortly",
  );
  await expect(page.getByText("111 µV/K", { exact: true })).toBeVisible({
    timeout: 3000,
  });
  await expect(chart(page).getByRole("alert")).toHaveCount(0);
  expect(bodies).toHaveLength(2);
});

test("a limit in a newer change's wait sends only the newer values", async ({
  page,
}) => {
  await open(page);
  let release: () => void = () => undefined;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const bodies = await collect(page, async (route, index) => {
    if (index === 0) {
      await held;
      await route.fulfill({
        status: 429,
        headers: { "Retry-After": "1" },
        json: { code: "rate_limited", message: "x", details: [] },
      });
    } else {
      await route.fulfill({ json: withRmse(222) });
    }
  });
  await load(page);
  await expect.poll(() => bodies.length).toBe(1);

  await eg(page).press("ArrowRight");
  release();

  await expect(page.getByText("222 µV/K", { exact: true })).toBeVisible({
    timeout: 4000,
  });
  await page.waitForTimeout(1200);
  expect(bodies).toHaveLength(2);
  // One step of 0,01 eV from 1000 K.
  expect(bodies[1]?.parameters.band_gap).toBe(1116.04518122);
  await expect(page.getByText("222 µV/K", { exact: true })).toBeVisible();
});

test("a limit with no time says to change a value, and does not repeat", async ({
  page,
}) => {
  await open(page);
  const bodies = await collect(
    page,
    (route) =>
      route.fulfill({
        status: 429,
        json: { code: "rate_limited", message: "x", details: [] },
      }),
    { fromData: true },
  );
  await load(page);

  await expect(chart(page).getByRole("alert")).toContainText("Change a value");
  await page.waitForTimeout(1200);
  expect(bodies).toHaveLength(1);
});

test("after an error, the RMSE says that it is not current", async ({
  page,
}) => {
  await open(page);
  await collect(page, (route, index) =>
    index === 0
      ? route.fulfill({ json: withRmse(111) })
      : route.fulfill({
          status: 422,
          json: { code: "calculation_failed", message: "x", details: [] },
        }),
  );
  await load(page);
  await expect(page.getByText("111 µV/K", { exact: true })).toBeVisible();
  await expect(page.getByText("not from the current values")).toHaveCount(0);

  await eg(page).press("ArrowRight");

  await expect(page.getByText("not from the current values")).toBeVisible();
});

test("a slider moved during interpolation waits, and then the latest goes", async ({
  page,
}) => {
  await open(page);
  const bodies = await collect(page, undefined, { fromData: true });
  await load(page);
  await expect.poll(() => bodies.length).toBe(1);
  let release: () => void = () => undefined;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/parse", async (route) => {
    await held;
    await route.fulfill({
      json: {
        ...PARSED,
        interpolated: {
          seebeck: {
            temperature_k: [100, 120],
            values: [1e-4, 2e-4],
            extrapolated: false,
            range_limited: false,
            measured_points_in_range: 1,
            underdetermined: false,
          },
        },
      },
    });
  });
  await page.getByRole("switch", { name: "Interpolate data" }).click();
  await page.waitForTimeout(500);

  await eg(page).press("ArrowRight");

  // The curve is out of date, and the page says that something is on its way.
  await expect(chart(page).getByText("Updating…")).toBeVisible();
  expect(bodies).toHaveLength(1);

  release();

  await expect.poll(() => bodies.length).toBe(2);
  // One step of 0,01 eV from 1000 K.
  expect(bodies[1]?.parameters.band_gap).toBe(1116.04518122);
  await expect(chart(page).getByText("Updating…")).toHaveCount(0);
});

test("a failed interpolation says why there is no RMSE, and the curve still goes", async ({
  page,
}) => {
  await open(page);
  const bodies = await collect(page);
  await load(page);
  await expect.poll(() => bodies.length).toBe(1);
  await page.route("**/api/parse", (route) =>
    route.fulfill({
      json: {
        ...PARSED,
        interpolation_failed: ["seebeck"],
        interpolation_failure_reasons: { seebeck: "no_overlap" },
      },
    }),
  );

  await page.getByRole("switch", { name: "Interpolate data" }).click();

  await expect(page.getByText("no usable interpolated values")).toBeVisible();
  await expect(page.getByText("appears here once")).toHaveCount(0);
  await expect.poll(() => bodies.at(-1)?.measurements).toEqual({});
});

test("no points in the fit range say so, rather than ask for data", async ({
  page,
}) => {
  await open(page);
  const bodies = await collect(page);
  await load(page);
  await expect.poll(() => bodies.length).toBe(1);

  await page.getByLabel("T min, K").fill("200");
  await page.getByLabel("T max, K").fill("300");
  await page.getByLabel("T max, K").blur();

  await expect(page.getByText("no points in the fit range")).toBeVisible();
  await expect(page.getByText("appears here once")).toHaveCount(0);
  await expect.poll(() => bodies.at(-1)?.measurements).toEqual({});
});

test("zeros in resistivity stay out of the request, and the panel says so", async ({
  page,
}) => {
  await open(page);
  const bodies = await collect(page, undefined, { fromData: true });
  await page.route("**/api/parse", (route) =>
    route.fulfill({
      json: {
        ...PARSED,
        measurements: {
          resistivity: {
            temperature_k: [100, 200, 300],
            values: [1e-5, 0, 2e-5],
            points: 3,
            min_temperature_k: 100,
            max_temperature_k: 300,
          },
        },
      },
    }),
  );

  await page
    .locator('input[type="file"]')
    .nth(1)
    .setInputFiles({
      name: "rho.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("T rho\n100 1\n"),
    });

  await expect.poll(() => bodies.length).toBe(1);
  expect(bodies[0]?.measurements).toEqual({
    resistivity: { temperature_k: [100, 300], values: [1e-5, 2e-5] },
  });
  await expect(page.getByText("ρ: points with a value of 0")).toBeVisible();
});

test("removing data preserves model curves and parameters and clears the RMSE", async ({
  page,
}) => {
  await open(page);
  let release: () => void = () => undefined;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const bodies = await collect(
    page,
    async (route, index) => {
      if (index > 0) {
        await held;
        await route
          .fulfill({
            json:
              Object.keys(
                (route.request().postDataJSON() as CalcBody).measurements,
              ).length === 0
                ? CALC
                : withRmse(222),
          })
          .catch(() => undefined);
      } else {
        await route.fulfill({ json: withRmse(111) });
      }
    },
    { fromData: true },
  );
  await load(page);
  await expect(page.getByText("111 µV/K", { exact: true })).toBeVisible();
  await eg(page).press("ArrowRight");
  await expect.poll(() => bodies.length).toBe(2);
  const gapBefore = await eg(page).getAttribute("aria-valuenow");

  await page
    .getByRole("button", { name: /Remove/ })
    .first()
    .click();

  await expect(modelLine(page)).toBeVisible();
  expect(await eg(page).getAttribute("aria-valuenow")).toBe(gapBefore);
  await expect(
    chart(page).locator(".scatterlayer .trace path.point"),
  ).toHaveCount(0);
  await expect(page.getByText("111 µV/K", { exact: true })).toHaveCount(0);
  release();
  await expect.poll(() => bodies.length).toBe(3);
  expect(bodies[2]?.measurements).toEqual({});
  expect(bodies[2]?.parameters).toEqual(bodies[1]?.parameters);
  await expect(modelLine(page)).toBeVisible();
  await expect(page.getByText("222 µV/K", { exact: true })).toHaveCount(0);
});

test("leaving the page ends a request, and coming back asks again", async ({
  page,
}) => {
  await open(page);
  const bodies = await collect(page);
  await load(page);
  await expect.poll(() => bodies.length).toBe(1);

  await page.getByRole("link", { name: "Results", exact: true }).click();
  await page.getByRole("link", { name: "Model fit" }).click();

  await expect.poll(() => bodies.length).toBe(2);
  await expect(modelLine(page)).toBeVisible();
});

test("the range holds the request back while interpolated values are on their way", async ({
  page,
}) => {
  await open(page);
  const bodies = await collect(page);
  let hold = false;
  let release: () => void = () => undefined;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/parse", async (route) => {
    const body = route.request().postDataJSON() as { interpolate?: object };
    if (hold) {
      await held;
    }
    await route.fulfill({
      json:
        body.interpolate === undefined
          ? PARSED
          : {
              ...PARSED,
              interpolated: {
                seebeck: {
                  temperature_k: [100, 120],
                  values: [1e-4, 2e-4],
                  extrapolated: true,
                  range_limited: false,
                  measured_points_in_range: 1,
                  underdetermined: false,
                },
              },
            },
    });
  });
  await load(page);
  await expect.poll(() => bodies.length).toBe(1);
  hold = true;

  await page.getByRole("switch", { name: "Interpolate data" }).click();
  await page.waitForTimeout(500);
  expect(bodies).toHaveLength(1);

  release();

  await expect.poll(() => bodies.length).toBe(2);
  expect(bodies[1]?.measurements).toEqual({
    seebeck: { temperature_k: [100, 120], values: [1e-4, 2e-4] },
  });
  expect(bodies[1]?.extrapolated).toBe(true);
});

test("with interpolation, measured and interpolated points are apart", async ({
  page,
}) => {
  await open(page);
  await collect(page);
  await page.route("**/api/parse", (route) => {
    const body = route.request().postDataJSON() as { interpolate?: object };
    return route.fulfill({
      json:
        body.interpolate === undefined
          ? PARSED
          : {
              ...PARSED,
              interpolated: {
                seebeck: {
                  temperature_k: [100, 120, 140, 160],
                  values: [1e-4, 2e-4, 2e-4, 1e-4],
                  extrapolated: false,
                  range_limited: false,
                  measured_points_in_range: 1,
                  underdetermined: false,
                },
              },
            },
    });
  });
  await load(page);
  const legend = (name: string) =>
    page.getByRole("listitem").filter({ hasText: new RegExp(`^${name}$`) });
  const points = page.locator(".scatterlayer .trace path.point");
  await expect(legend("Measurements")).toBeVisible();
  await expect(legend("Interpolated")).toHaveCount(0);
  await expect(points).toHaveCount(3);

  await page.getByRole("switch", { name: "Interpolate data" }).click();

  // All 3 measured points stay, also the 2 outside the fit range, with the 4 interpolated.
  await expect(legend("Interpolated")).toBeVisible();
  await expect(legend("Measurements")).toBeVisible();
  await expect(points).toHaveCount(7);

  await page.getByRole("switch", { name: "Interpolate data" }).click();
  await expect(legend("Interpolated")).toHaveCount(0);
  await expect(points).toHaveCount(3);
});

test("a failed interpolation leaves the measured points only", async ({
  page,
}) => {
  await open(page);
  await collect(page);
  await load(page);
  await expect(page.locator(".scatterlayer .trace path.point")).toHaveCount(3);
  await page.route("**/api/parse", (route) =>
    route.fulfill({
      json: {
        ...PARSED,
        interpolation_failed: ["seebeck"],
        interpolation_failure_reasons: { seebeck: "no_overlap" },
      },
    }),
  );

  await page.getByRole("switch", { name: "Interpolate data" }).click();

  await expect(page.getByText("no usable interpolated values")).toBeVisible();
  await expect(page.locator(".scatterlayer .trace path.point")).toHaveCount(3);
  await expect(
    page.getByRole("listitem").filter({ hasText: /^Interpolated$/ }),
  ).toHaveCount(0);
});

test("known errors of a result are described", async ({ page }) => {
  await open(page);
  await collect(page, (route) =>
    route.fulfill({
      json: { ...withRmse(111), known_issues: ["collapsed_m_eff"] },
    }),
  );

  await load(page);

  await expect(
    page.getByText(
      "Unreliable: With m₂/m₁ near 0, the fit can be poorly conditioned. The data may not determine the band parameters separately, and results can differ between machines.",
    ),
  ).toBeVisible();
});

test("an RMSE that is not finite says so", async ({ page }) => {
  await open(page);
  await collect(page, (route) => route.fulfill({ json: withRmse(null) }));

  await load(page);

  await expect(page.getByText("not finite", { exact: true })).toBeVisible();
});

test("current partial curves replace an earlier snapshot and keep isolated points visible", async ({
  page,
}) => {
  await open(page);
  const bodies = await collect(page, (route, index) =>
    route.fulfill({
      json:
        index === 0
          ? withRmse(108.4)
          : {
              ...CALC,
              temperature_k: [100, 200, 300, 400, 500],
              curves: { seebeck_v_per_k: [1e-5, null, 3e-5, 4e-5, null] },
              rmse: {},
              issues: [
                {
                  scope: "curve",
                  quantity: "seebeck_v_per_k",
                  temperature_k: [200, 500],
                  code: "non_finite_result",
                },
                {
                  scope: "rmse",
                  quantity: "seebeck",
                  temperature_k: [100],
                  code: "non_finite_result",
                },
              ],
            },
    }),
  );
  await load(page);
  await expect(page.getByText("108,4 µV/K", { exact: true })).toBeVisible();
  await eg(page).press("ArrowRight");
  await expect.poll(() => bodies.length).toBe(2);
  await expect(
    chart(page).getByText(/model curve unavailable at 200; 500 K/),
  ).toBeVisible();
  // The chart's head shows no RMSE.
  await expect(chart(page).getByText(/RMSE/)).toHaveCount(0);
  await expect(page.getByText("108,4 µV/K", { exact: true })).toHaveCount(0);
  // Two adjacent finite values make a line; the isolated value has its own visible marker.
  // The model curve is the trace with a line; the measured points come before it.
  const trace = chart(page)
    .locator(".scatterlayer .trace")
    .filter({ has: page.locator("path.js-line") })
    .first();
  await expect(trace.locator("path.point")).toHaveCount(3);
  await expect(trace.locator("path.point").first()).toBeVisible();
  expect(
    await trace
      .locator("path.point")
      .evaluateAll((points) =>
        points.map((point) => point.getBoundingClientRect().width > 0),
      ),
  ).toEqual([true, false, false]);
  // Each separate segment has at most one line command; no line crosses a null.
  const segments = await trace
    .locator("path.js-line")
    .evaluateAll((paths) => paths.map((path) => path.getAttribute("d") ?? ""));
  expect(segments.filter((segment) => segment.includes("L"))).toHaveLength(1);
  expect(
    segments.every((segment) => (segment.match(/L/g) ?? []).length <= 1),
  ).toBe(true);
});
