import { bands } from "./support/bands";
import { expect, test, type Page } from "@playwright/test";

import { chart, show } from "./support/fitScreen";
import { serveModels } from "./support/models";

interface CalcBody {
  kind?: string;
  fit_mode: string;
  measurements: Record<string, unknown>;
  parameters: Record<string, number>;
}

const CURVES: Record<string, Record<string, number[]>> = {
  measured: {
    seebeck_v_per_k: [1e-4, 2e-4, 1.5e-4],
    resistivity_ohm_m: [1e-5, 2e-5, 3e-5],
    hall_m3_per_c: [1e-9, 2e-9, 3e-9],
  },
  chemical_potential: { chemical_potential_k: [-100, -150, -200] },
  electrical_conductivity: { electrical_conductivity_s_per_m: [1e5, 8e4, 6e4] },
  seebeck_by_band: {
    seebeck_band_1_v_per_k: [2e-4, 3e-4, 2e-4],
    seebeck_band_2_v_per_k: [-1e-4, -1e-4, -5e-5],
  },
};

const parsedFor = (quantity: string) => ({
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
  await serveModels(page);
  const bodies: CalcBody[] = [];
  await page.route("**/api/calc", (route) => {
    const body = route.request().postDataJSON() as CalcBody;
    bodies.push(body);
    return route.fulfill({
      json: {
        temperature_k: [100, 300, 500],
        curves: CURVES[body.kind ?? "measured"],
        known_issues: [],
        rmse: {},
      },
    });
  });
  await page.route("**/api/parse", (route) => {
    const { expected } = route.request().postDataJSON() as {
      expected: string;
    };
    return route.fulfill({ json: parsedFor(expected) });
  });
  await page.goto("/fit");
  await expect(page.getByRole("slider", { name: "EF" })).toBeVisible();
  return bodies;
}

/**
 * The requests of the selected mode, a live view: not those of R_H from the current values, which a
 * mode without R_H asks of the mode with it. The tests that use it stay in modes without R_H.
 */
function ownMode(bodies: CalcBody[]): CalcBody[] {
  return new Proxy(bodies, {
    get(target, key) {
      const own = target.filter(({ fit_mode }) => !fit_mode.endsWith("_rh"));
      if (key === "length") return own.length;
      const value = Reflect.get(own, key) as unknown;
      return typeof value === "function" ? value.bind(own) : value;
    },
    set(target, key, value) {
      // Only `bodies.length = 0`, which starts over.
      if (key === "length" && value === 0) target.length = 0;
      return true;
    },
  });
}

// The first chart, which each test sets to what it is about. The others keep their own.
const lines = (page: Page) =>
  chart(page).locator(".scatterlayer .trace path.js-line");
const legend = (page: Page, name: string) =>
  chart(page)
    .getByRole("listitem")
    .filter({ hasText: new RegExp(`^${name}$`) });
const yTitle = (page: Page) => chart(page).locator(".ytitle");

async function load(page: Page, slot: number) {
  await page
    .locator('input[type="file"]')
    .nth(slot)
    .setInputFiles({
      name: `f${String(slot)}.txt`,
      mimeType: "text/plain",
      buffer: Buffer.from("T x\n100 1\n"),
    });
  await expect(page.getByText(/^2 points/).first()).toBeVisible();
}

test("each chart has a choice of what it shows, by name", async ({ page }) => {
  await open(page);
  const select = page.getByRole("combobox", {
    name: "Quantity shown in chart 1",
  });
  await expect(select).toHaveText("Seebeck S(T)");
  await expect(
    page.getByRole("combobox", { name: "Quantity shown in chart 4" }),
  ).toHaveText("Band diagram E(k)");

  await select.click();
  await expect(page.getByRole("option")).toHaveText([
    "Seebeck S(T)",
    "Conductivity σ(T)",
    "Resistivity ρ(T)",
    "Hall coefficient RH(T)",
    "Chemical potential μ(T)",
    "Thermal conductivity κe(T)",
    "Bipolar thermal conductivity κbip(T)",
    "Lorenz number L(T)",
    "Band contributions",
    "Carrier concentration by band",
    "Band diagram E(k)",
  ]);
  await page.keyboard.press("Escape");
  await show(page, "Resistivity ρ(T)");

  await expect(select).toHaveText("Resistivity ρ(T)");
  await expect(lines(page)).toHaveCount(1);
});

test("supported quantities preview curves and unsupported quantities explain why", async ({
  page,
}) => {
  const bodies = await open(page);

  await expect(legend(page, "Model")).toBeVisible();

  // A mode without RH still draws it, from the mode that fits it, with no data and no RMSE.
  await show(page, "Hall coefficient RH(T)");
  await expect(legend(page, "Model")).toBeVisible();
  await expect(
    chart(page).getByText(
      "RH from the current values. This fit mode does not fit RH.",
    ),
  ).toBeVisible();
  const hall = bodies.find(({ fit_mode }) => fit_mode.endsWith("_s_rho_rh"));
  expect(hall?.measurements).toEqual({});
  await expect(chart(page).getByText(/not part of this prototype/)).toHaveCount(
    0,
  );

  await bands(page, 1);
  await show(page, "Band contributions");
  await expect(chart(page).getByText("DPB only")).toBeVisible();
  await expect(chart(page).getByText("two-parabolic-band model")).toBeVisible();
});

test("ρ and RH draw their own curves, units and points", async ({ page }) => {
  await open(page);
  await load(page, 1);

  await show(page, "Resistivity ρ(T)");

  await expect(yTitle(page)).toHaveText("ρ, µΩ·m");
  await expect(lines(page)).toHaveCount(1);
  await expect(legend(page, "Measurements")).toBeVisible();
  await expect(legend(page, "Model")).toBeVisible();

  await show(page, "Seebeck S(T)");
  await expect(legend(page, "Model")).toBeVisible();
  await expect(legend(page, "Measurements")).toHaveCount(0);
});

test("RH has a curve in every mode, fitted only in the mode with it", async ({
  page,
}) => {
  await open(page);
  await load(page, 2);
  await show(page, "Hall coefficient RH(T)");

  await expect(yTitle(page)).toHaveText("RH, m³/C");
  await expect(legend(page, "Measurements")).toBeVisible();
  await expect(legend(page, "Model")).toBeVisible();
  await expect(
    chart(page).getByText(/This fit mode does not fit RH/),
  ).toBeVisible();

  await page.getByRole("radio", { name: "S + ρ + RH", exact: true }).click();

  await expect(legend(page, "Model")).toBeVisible();
  await expect(page.getByText(/does not fit RH/)).toHaveCount(0);
});

test("μ needs no data, has band edges, and follows Eg", async ({ page }) => {
  const bodies = await open(page);

  await show(page, "Chemical potential μ(T)");

  await expect.poll(() => bodies.at(-1)?.kind).toBe("chemical_potential");
  await page.waitForTimeout(400);
  expect(
    bodies.filter(({ kind }) => kind === "chemical_potential"),
  ).toHaveLength(1);
  expect(bodies.at(-1)?.measurements).toEqual({});
  await expect(yTitle(page)).toHaveText("μ, eV");
  await expect(lines(page)).toHaveCount(1);
  await expect(page.getByText("band 1 top")).toBeVisible();
  await expect(page.getByText("band 2 bottom (Eg)")).toBeVisible();

  await bands(page, 1);
  await expect(page.getByText("band edge", { exact: true })).toBeVisible();
  await expect(page.getByText("band 1 top")).toHaveCount(0);
});

test("contributions draw the total and each band, with no data", async ({
  page,
}) => {
  // R_H from the current values, which chart 3 asks of the mode with R_H, is apart.
  const bodies = ownMode(await open(page));

  await show(page, "Band contributions");

  await expect(legend(page, "Total S")).toBeVisible();
  await expect(legend(page, "band 1 contribution")).toBeVisible();
  await expect(legend(page, "band 2 contribution")).toBeVisible();
  await expect(lines(page)).toHaveCount(3);
  await expect(yTitle(page)).toHaveText("S, µV/K");
  await page.waitForTimeout(400);
  expect(bodies).toHaveLength(2);
  expect(bodies.map(({ kind }) => kind).sort()).toEqual([
    "seebeck_by_band",
    undefined,
  ]);
});

test("σ draws the model alone, says why, and needs ρ in the mode", async ({
  page,
}) => {
  const bodies = await open(page);
  await load(page, 1);

  await show(page, "Conductivity σ(T)");

  await expect(yTitle(page)).toHaveText("σ, S/m");
  await expect(lines(page)).toHaveCount(1);
  await expect(legend(page, "Model")).toBeVisible();
  await expect(legend(page, "Measurements")).toHaveCount(0);
  await expect(
    chart(page).getByText(/^The model's σ only: measured points would be 1\/ρ/),
  ).toBeVisible();
  await expect
    .poll(() => bodies.map(({ kind }) => kind))
    .toContain("electrical_conductivity");
  expect(
    bodies.find(({ kind }) => kind === "electrical_conductivity")?.measurements,
  ).toEqual({});

  await page.getByRole("radio", { name: "S", exact: true }).click();
  await expect(chart(page).getByText("Needs ρ(T)")).toBeVisible();
  await expect(
    chart(page).getByText(/only a fit mode with ρ finds/),
  ).toBeVisible();
  await expect(lines(page)).toHaveCount(0);
});

test("two charts of the same curve ask for it once", async ({ page }) => {
  const bodies = await open(page);

  await show(page, "Chemical potential μ(T)", 1);
  await show(page, "Chemical potential μ(T)", 2);
  await expect(
    chart(page, 2).locator(".scatterlayer .trace path.js-line"),
  ).toHaveCount(1);
  await expect(lines(page)).toHaveCount(1);

  const asked = () =>
    bodies.filter(({ kind }) => kind === "chemical_potential").length;
  const before = asked();
  await page.getByRole("slider", { name: "Eg" }).press("ArrowRight");
  await expect.poll(asked).toBe(before + 1);
  await page.waitForTimeout(400);
  expect(asked()).toBe(before + 1);

  // A chart that stops showing it leaves the request to the other.
  await show(page, "Seebeck S(T)", 1);
  await page.getByRole("slider", { name: "Eg" }).press("ArrowRight");
  await expect.poll(asked).toBe(before + 2);
  await show(page, "Seebeck S(T)", 2);
  const last = asked();
  await page.getByRole("slider", { name: "Eg" }).press("ArrowRight");
  await page.waitForTimeout(400);
  expect(asked()).toBe(last);
});

test("other curves are asked for only while their tab is open", async ({
  page,
}) => {
  // R_H from the current values, which chart 3 asks of the mode with R_H, is apart.
  const bodies = ownMode(await open(page));
  // The S tab previews the model before data load; this test starts from the data's request.
  await expect.poll(() => bodies.length).toBe(1);
  expect(bodies[0]?.measurements).toEqual({});
  bodies.length = 0;
  await load(page, 0);
  await expect.poll(() => bodies.length).toBe(1);
  expect(bodies[0]?.kind).toBeUndefined();
  expect(Object.keys(bodies[0]?.measurements ?? {})).toEqual(["seebeck"]);

  await show(page, "Chemical potential μ(T)");
  await expect
    .poll(() => bodies.filter(({ kind }) => kind !== undefined))
    .toHaveLength(1);

  // The API refuses measurements with other kinds of curve.
  expect(bodies.find(({ kind }) => kind !== undefined)?.measurements).toEqual(
    {},
  );

  await show(page, "Seebeck S(T)");
  const count = bodies.length;
  await page.getByRole("slider", { name: "Eg" }).press("ArrowRight");
  await expect.poll(() => bodies.length).toBe(count + 1);
  await page.waitForTimeout(400);
  expect(bodies).toHaveLength(count + 1);
  expect(bodies.at(-1)?.kind).toBeUndefined();
  // One step of 0,01 eV from 1000 K.
  expect(bodies.at(-1)?.parameters.band_gap).toBe(1116.04518122);
});

test("a change on a tab asks for both, and the RMSE stays live", async ({
  page,
}) => {
  // R_H from the current values, which chart 3 asks of the mode with R_H, is apart.
  const bodies = ownMode(await open(page));
  await load(page, 0);
  await show(page, "Chemical potential μ(T)");
  await expect
    .poll(() => bodies.filter(({ kind }) => kind !== undefined))
    .toHaveLength(1);
  const count = bodies.length;

  await page.getByRole("slider", { name: "Eg" }).press("ArrowRight");

  await expect.poll(() => bodies.length).toBe(count + 2);
  await page.waitForTimeout(400);
  expect(bodies).toHaveLength(count + 2);
  expect(
    bodies
      .slice(-2)
      .map(({ kind }) => kind)
      .sort(),
  ).toEqual(["chemical_potential", undefined]);
});

test("a failed curve of a tab says so there, and not on the others", async ({
  page,
}) => {
  await open(page);
  await load(page, 0);
  await page.route("**/api/calc", (route) => {
    const body = route.request().postDataJSON() as CalcBody;
    return body.kind === "chemical_potential"
      ? route.fulfill({
          status: 422,
          json: { code: "calculation_failed", message: "x", details: [] },
        })
      : route.fulfill({
          json: {
            temperature_k: [100, 300, 500],
            curves: CURVES.measured,
            known_issues: [],
            rmse: {},
          },
        });
  });

  await show(page, "Chemical potential μ(T)");
  await expect(chart(page).getByRole("alert")).toContainText("no result");

  await show(page, "Seebeck S(T)");
  await expect(chart(page).getByRole("alert")).toHaveCount(0);
});

test("a failure of S does not show on μ, and the RMSE says it is old", async ({
  page,
}) => {
  await open(page);
  await page.route("**/api/calc", (route) => {
    const body = route.request().postDataJSON() as CalcBody;
    return route.fulfill({
      json: {
        temperature_k: [100, 300, 500],
        curves: CURVES[body.kind ?? "measured"],
        known_issues: [],
        rmse: { seebeck: { value: 111, unit: "uV/K" } },
      },
    });
  });
  await load(page, 0);
  await expect(page.getByText("111 µV/K", { exact: true })).toBeVisible();
  await show(page, "Chemical potential μ(T)");
  await expect(lines(page)).toHaveCount(1);
  await page.route("**/api/calc", (route) => {
    const body = route.request().postDataJSON() as CalcBody;
    return body.kind === undefined
      ? route.fulfill({
          status: 422,
          json: { code: "calculation_failed", message: "x", details: [] },
        })
      : route.fulfill({
          json: {
            temperature_k: [100, 300, 500],
            curves: CURVES[body.kind],
            known_issues: [],
            rmse: {},
          },
        });
  });

  await page.getByRole("slider", { name: "Eg" }).press("ArrowRight");

  await expect(page.getByText("not from the current values")).toBeVisible();
  await expect(chart(page).getByRole("alert")).toHaveCount(0);
  await show(page, "Seebeck S(T)");
  await expect(chart(page).getByRole("alert")).toContainText("no result");
});

test("known errors of a tab's curves are named while it is open", async ({
  page,
}) => {
  await open(page);
  await page.route("**/api/calc", (route) => {
    const body = route.request().postDataJSON() as CalcBody;
    return route.fulfill({
      json: {
        temperature_k: [100, 300, 500],
        curves: CURVES[body.kind ?? "measured"],
        known_issues: body.kind === undefined ? [] : ["collapsed_m_eff"],
        rmse: {},
      },
    });
  });

  await show(page, "Band contributions");
  await expect(
    page.getByText(/the fit can be poorly conditioned/),
  ).toBeVisible();

  await show(page, "Seebeck S(T)");
  await expect(page.getByText(/the fit can be poorly conditioned/)).toHaveCount(
    0,
  );
});

function hold() {
  let release: () => void = () => undefined;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  return { held, release: () => release() };
}

const answerFor = (body: CalcBody, issues: string[] = []) => ({
  temperature_k: [100, 300, 500],
  curves: CURVES[body.kind ?? "measured"],
  known_issues: issues,
  rmse: {},
});

test("known errors of a tab go with it at once, also if the next curve fails", async ({
  page,
}) => {
  await open(page);
  await page.route("**/api/calc", (route) => {
    const body = route.request().postDataJSON() as CalcBody;
    return route.fulfill({
      json: answerFor(
        body,
        body.kind === "seebeck_by_band" ? ["collapsed_m_eff"] : [],
      ),
    });
  });
  await show(page, "Band contributions");
  await expect(
    page.getByText(/the fit can be poorly conditioned/),
  ).toBeVisible();
  const gate = hold();
  await page.route("**/api/calc", async (route) => {
    await gate.held;
    await route.fulfill({
      status: 422,
      json: { code: "calculation_failed", message: "x", details: [] },
    });
  });

  await show(page, "Chemical potential μ(T)");
  await expect(page.getByText(/the fit can be poorly conditioned/)).toHaveCount(
    0,
  );

  gate.release();
  await expect(chart(page).getByRole("alert")).toContainText("no result");
  await expect(page.getByText(/the fit can be poorly conditioned/)).toHaveCount(
    0,
  );
  await expect(chart(page).getByRole("alert")).not.toContainText("last curve");
});

test("a change of mode takes the old curve away at once, and says it waits", async ({
  page,
}) => {
  await open(page);
  await show(page, "Chemical potential μ(T)");
  await expect(lines(page)).toHaveCount(1);
  const gate = hold();
  await page.route("**/api/calc", async (route) => {
    const body = route.request().postDataJSON() as CalcBody;
    await gate.held;
    await route.fulfill({ json: answerFor(body) });
  });

  await page.getByRole("radio", { name: "S", exact: true }).click();

  await expect(lines(page)).toHaveCount(0);
  await expect(page.getByText("Updating…")).toBeVisible();

  gate.release();
  await expect(lines(page)).toHaveCount(1);
  await expect(page.getByText("Updating…")).toHaveCount(0);
});

for (const detail of [null, "chemical_potential_dpb_fermi_energy"]) {
  test(`a failed curve of a new mode leaves no old curve (${detail ?? "general error"})`, async ({
    page,
  }) => {
    await open(page);
    await load(page, 0);
    await expect(lines(page)).toHaveCount(1);
    await page.route("**/api/calc", (route) =>
      route.fulfill({
        status: 422,
        json: {
          code: "calculation_failed",
          message: "x",
          details:
            detail === null
              ? []
              : [
                  {
                    code: detail,
                    message: "x",
                    location: ["body", "parameters"],
                  },
                ],
        },
      }),
    );

    await page.getByRole("radio", { name: "S", exact: true }).click();

    await expect(chart(page).getByRole("alert")).toContainText(
      detail === null
        ? "no result"
        : "Set EF below the higher band edge, max(0, Eg).",
    );
    await expect(chart(page).getByRole("alert")).not.toContainText(
      "last curve",
    );
    await expect(lines(page)).toHaveCount(0);
  });
}

test("a failure of the last mode goes at once with the change of mode", async ({
  page,
}) => {
  await open(page);
  await page.route("**/api/calc", (route) =>
    route.fulfill({
      status: 422,
      json: { code: "calculation_failed", message: "x", details: [] },
    }),
  );
  await load(page, 0);
  await expect(chart(page).getByRole("alert")).toContainText("no result");
  const gate = hold();
  await page.route("**/api/calc", async (route) => {
    const body = route.request().postDataJSON() as CalcBody;
    await gate.held;
    await route.fulfill({ json: answerFor(body) });
  });

  await page.getByRole("radio", { name: "S", exact: true }).click();

  await expect(chart(page).getByRole("alert")).toHaveCount(0);
  gate.release();
});

test("failed contributions beside the total do not call it the last curve", async ({
  page,
}) => {
  await open(page);
  await page.route("**/api/calc", (route) => {
    const body = route.request().postDataJSON() as CalcBody;
    return body.kind === "seebeck_by_band"
      ? route.fulfill({
          status: 422,
          json: { code: "calculation_failed", message: "x", details: [] },
        })
      : route.fulfill({ json: answerFor(body) });
  });

  await show(page, "Band contributions");

  await expect(lines(page)).toHaveCount(1);
  await expect(chart(page).getByRole("alert")).toContainText("no result");
  await expect(chart(page).getByRole("alert")).not.toContainText("last curve");
});

test("a new value keeps the curve while waiting", async ({ page }) => {
  await open(page);
  await show(page, "Chemical potential μ(T)");
  await expect(lines(page)).toHaveCount(1);
  const gate = hold();
  await page.route("**/api/calc", async (route) => {
    const body = route.request().postDataJSON() as CalcBody;
    await gate.held;
    await route.fulfill({ json: answerFor(body) });
  });

  await page.getByRole("slider", { name: "Eg" }).press("ArrowRight");
  await page.waitForTimeout(400);

  await expect(lines(page)).toHaveCount(1);
  gate.release();
});

test("a tab says nothing about curves it does not draw", async ({ page }) => {
  await open(page);
  // One band in S, as the model keeps it for when the test comes back to it.
  await bands(page, 1);
  await page.getByRole("radio", { name: "S", exact: true }).click();
  await bands(page, 2);
  await load(page, 0);
  await expect(lines(page)).toHaveCount(1);
  const gate = hold();
  await page.route("**/api/calc", async (route) => {
    await gate.held;
    await route.fulfill({
      status: 422,
      json: { code: "calculation_failed", message: "x", details: [] },
    });
  });
  await bands(page, 1);
  await show(page, "Band contributions");
  await expect(page.getByText("DPB only")).toBeVisible();

  // Well past the indicator's delay, which the next tab shows has come.
  await page.waitForTimeout(1000);
  await expect(page.getByText("Updating…")).toHaveCount(0);
  await show(page, "Seebeck S(T)");
  await expect(page.getByText("Updating…")).toBeVisible();

  gate.release();
  await expect(chart(page).getByRole("alert")).toContainText("no result");

  // With the failure known to have arrived, the tabs that do not draw it stay quiet.
  await show(page, "Resistivity ρ(T)");
  await expect(chart(page).getByRole("alert")).toHaveCount(0);
  await show(page, "Band contributions");
  await expect(chart(page).getByRole("alert")).toHaveCount(0);
});

const countRedraws = (page: Page) =>
  page.evaluate(() => {
    const plot = document.querySelector(".js-plotly-plot") as unknown as {
      on: (event: string, listener: () => void) => void;
    };
    Object.assign(window, { redraws: 0 });
    plot.on("plotly_afterplot", () => {
      const counter = window as unknown as { redraws: number };
      counter.redraws += 1;
    });
  });
const redraws = (page: Page) =>
  page.evaluate(() => (window as unknown as { redraws: number }).redraws);

test("a slider does not redraw a chart whose values have not changed", async ({
  page,
}) => {
  await open(page);
  await load(page, 0);
  await expect(lines(page)).toHaveCount(1);
  await page.waitForTimeout(300);
  const gate = hold();
  await page.route("**/api/calc", async (route) => {
    const body = route.request().postDataJSON() as CalcBody;
    await gate.held;
    await route.fulfill({ json: answerFor(body) });
  });
  await countRedraws(page);

  for (let move = 0; move < 5; move += 1) {
    await page.getByRole("slider", { name: "Eg" }).press("ArrowRight");
  }
  await page.waitForTimeout(300);

  expect(await redraws(page)).toBe(0);

  // The same plot is still there, as an answer does redraw it.
  gate.release();
  await expect.poll(() => redraws(page)).toBeGreaterThan(0);
});

test("on μ, an answer about S does not redraw the chart", async ({ page }) => {
  await open(page);
  await load(page, 0);
  await show(page, "Chemical potential μ(T)");
  await expect(lines(page)).toHaveCount(1);
  await expect(page.getByText("band 1 top")).toBeVisible();
  await page.waitForTimeout(300);
  const gate = hold();
  await page.route("**/api/calc", async (route) => {
    const body = route.request().postDataJSON() as CalcBody;
    if (body.kind !== undefined) {
      await gate.held;
    }
    await route.fulfill({
      json: {
        ...answerFor(body),
        rmse: { seebeck: { value: 333, unit: "uV/K" } },
      },
    });
  });
  await countRedraws(page);

  // E_F does not reach this tab's lines, unlike E_g.
  await page.getByRole("slider", { name: "EF" }).press("ArrowRight");

  await expect(page.getByText("333 µV/K", { exact: true })).toBeVisible();
  expect(await redraws(page)).toBe(0);

  gate.release();
  await expect.poll(() => redraws(page)).toBeGreaterThan(0);
});

test("the panel does not ask for data that are loaded", async ({ page }) => {
  await open(page);
  await expect(page.getByText("appears here once")).toBeVisible();
  await page.route("**/api/calc", (route) => {
    const body = route.request().postDataJSON() as CalcBody;
    return route.fulfill({
      json: {
        ...answerFor(body),
        rmse: { seebeck: { value: 111, unit: "uV/K" } },
      },
    });
  });
  await load(page, 0);
  await expect(page.getByText("111 µV/K", { exact: true })).toBeVisible();
  const gate = hold();
  await page.route("**/api/calc", async (route) => {
    await gate.held;
    await route.fulfill({
      status: 422,
      json: { code: "calculation_failed", message: "x", details: [] },
    });
  });

  await page.getByRole("radio", { name: "S", exact: true }).click();

  // While it waits, the old value has gone, and nothing asks for data.
  await expect(page.getByText("111 µV/K", { exact: true })).toHaveCount(0);
  await expect(page.getByText("appears here once")).toHaveCount(0);
  await expect(page.getByText("could not be calculated")).toHaveCount(0);

  gate.release();

  await expect(
    page.getByText("The RMSE could not be calculated for the current values."),
  ).toBeVisible();
  await expect(page.getByText("appears here once")).toHaveCount(0);
});

test("removing the data asks for them again", async ({ page }) => {
  await open(page);
  await load(page, 0);
  await expect(page.getByText("appears here once")).toHaveCount(0);

  await page
    .getByRole("button", { name: /Remove/ })
    .first()
    .click();

  await expect(page.getByText("appears here once")).toBeVisible();
});

test("each chart keeps its choice when moving to another screen and back", async ({
  page,
}) => {
  await open(page);
  await show(page, "Chemical potential μ(T)");

  await page.getByRole("link", { name: "Results", exact: true }).click();
  await page.getByRole("link", { name: "Model fit" }).click();

  await expect(
    page.getByRole("combobox", { name: "Quantity shown in chart 1" }),
  ).toHaveText("Chemical potential μ(T)");
});

test("σ draws 1/ρ of the data as points, from the server, beside the model", async ({
  page,
}) => {
  const bodies = await open(page);
  await page.unroute("**/api/calc");
  await page.route("**/api/calc", (route) => {
    const body = route.request().postDataJSON() as CalcBody;
    bodies.push(body);
    const kind = body.kind ?? "measured";
    return route.fulfill({
      json: {
        temperature_k: [100, 300, 500],
        curves: CURVES[kind],
        known_issues: [],
        rmse: {},
        ...(kind === "measured" && "resistivity" in body.measurements
          ? {
              measured_points: {
                electrical_conductivity_s_per_m: {
                  temperature_k: [100, 200],
                  values: [1e5, 5e4],
                },
              },
            }
          : {}),
      },
    });
  });
  await load(page, 1);
  await show(page, "Conductivity σ(T)");

  await expect(legend(page, "1/ρ of the data")).toBeVisible();
  await expect(legend(page, "Model")).toBeVisible();
  await expect(
    chart(page).getByText(/^Points are 1\/ρ of the ρ data/),
  ).toBeVisible();
  // The points come with the measured request, which sends the ρ data once.
  expect(
    bodies.some(
      ({ kind, measurements }) =>
        kind === undefined && "resistivity" in measurements,
    ),
  ).toBe(true);
});

test("σ says each failure of the requests it draws from, as one hides no other", async ({
  page,
}) => {
  await open(page);
  await load(page, 1);
  await show(page, "Conductivity σ(T)");
  await page.unroute("**/api/calc");
  await page.route("**/api/calc", (route) => {
    const { kind } = route.request().postDataJSON() as CalcBody;
    return kind === undefined
      ? route.fulfill({
          status: 422,
          json: { code: "calculation_failed", message: "x", details: [] },
        })
      : route.fulfill({
          status: 500,
          json: { code: "internal_error", message: "x", details: [] },
        });
  });
  await page.getByRole("slider", { name: "Eg" }).press("ArrowRight");

  const alerts = chart(page).getByRole("alert");
  await expect(alerts).toHaveCount(2);
  await expect(alerts.nth(0)).toContainText(
    "The calculation has no result for these parameters.",
  );
  await expect(alerts.nth(1)).toContainText("The server is not responding.");
});

test("with σ the only chart of the measured curves, its points still come", async ({
  page,
}) => {
  const bodies = await open(page);
  await page.unroute("**/api/calc");
  await page.route("**/api/calc", (route) => {
    const body = route.request().postDataJSON() as CalcBody;
    bodies.push(body);
    const kind = body.kind ?? "measured";
    return route.fulfill({
      json: {
        temperature_k: [100, 300, 500],
        curves: CURVES[kind],
        known_issues: [],
        rmse: {},
        ...(kind === "measured" && "resistivity" in body.measurements
          ? {
              measured_points: {
                electrical_conductivity_s_per_m: {
                  temperature_k: [100, 200],
                  values: [1e5, 5e4],
                },
              },
            }
          : {}),
      },
    });
  });
  // No other chart draws a measured curve.
  await show(page, "Conductivity σ(T)", 1);
  await show(page, "Chemical potential μ(T)", 2);
  await show(page, "Chemical potential μ(T)", 3);
  await load(page, 1);

  await expect(legend(page, "1/ρ of the data")).toBeVisible();
  expect(
    bodies.some(
      ({ kind, measurements }) =>
        kind === undefined && "resistivity" in measurements,
    ),
  ).toBe(true);
});

test("each chart saves as a picture named after it", async ({ page }) => {
  await open(page);
  const save = page.getByRole("button", {
    name: "Save Seebeck S(T) as an image",
  });
  await expect(save).toBeVisible();
  await save.hover();
  await expect(
    page.getByRole("tooltip").filter({ hasText: "Save as image" }),
  ).toBeVisible();
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    save.click(),
  ]);
  expect(download.suggestedFilename()).toBe("seeband-seebeck-s-t.png");
  // One button for each chart with a drawing.
  expect(
    await page.getByRole("button", { name: /^Save .* as an image$/ }).count(),
  ).toBeGreaterThanOrEqual(2);
});
