import { readFileSync } from "node:fs";

import type { Page } from "@playwright/test";
import type { components } from "@seeband/api-client";
import { strFromU8, unzipSync } from "fflate";

import type { FitEvent } from "@shared/api";

import { bandRow, bands, expectConfiguration } from "./support/bands";
import { clickRun } from "./support/fake-fit";
import { chart, fitBadges, show } from "./support/fit-screen";
import { EXAMPLES_DIR as EXAMPLES } from "./support/paths";
import { expect, test } from "./support/test";

// Against a real API, as the mock's answers do not depend on the file. See the README.
/** A number of an example file as Row 1 shows it: two decimals, in exponent form if written so. */
const twoDecimals = (written: string | undefined): string => {
  const value = Number(written);
  const text = /e/i.test(written ?? "")
    ? value
        .toExponential(2)
        .replace(/^(-?[\d.]+?)\.?0*e/, "$1e")
        .replace("e+", "e")
    : String(Number(value.toFixed(2)));

  return text.replace(".", ",").replaceAll("-", "−");
};

test.skip(
  process.env.SEEBAND_API_TARGET === undefined,
  "Needs a real API, through SEEBAND_API_TARGET",
);

/** Historical neural parity deliberately asks the same real server for its legacy registry. */
const useLegacyRegistry = async (page: Page) => {
  await page.route(/\/api\/models(?:\?.*)?$/, async (route) => {
    const url = new URL(route.request().url());
    url.searchParams.delete("parameterization");
    const response = await route.fetch({ url: url.toString() });
    await route.fulfill({ response });
  });
};

const slots = (page: Page) => page.locator("[data-file-slot]");

type Schemas = components["schemas"];

const SYMBOL_OF_SUFFIX = { see: "S", rho: "ρ", hall: "RH" } as const;

/**
 * Chooses a file for the next empty slot, then names the quantity of its second column, which
 * loads it, as the examples have no header.
 */
const loadExample = async (page: Page, name: string) => {
  const suffix = /_(see|rho|hall)\.txt$/.exec(name)?.[1] as
    keyof typeof SYMBOL_OF_SUFFIX | undefined;

  if (suffix === undefined) {
    throw new Error(`No quantity in the name ${name}`);
  }
  await page
    .locator('input[type="file"]')
    .first()
    .setInputFiles(`${EXAMPLES}${name}`);
  await page
    .getByRole("combobox", { name: "Quantity for column Column 2" })
    .click();
  await page
    .getByRole("option", { name: SYMBOL_OF_SUFFIX[suffix], exact: true })
    .click();
};

for (const example of ["01_Fe2VAl09Si01", "02_SiP", "03_AWI32_SI"]) {
  test(`all files of ${example} load`, async ({ page }) => {
    await page.goto("/fit");
    await page.getByRole("radio", { name: "S + ρ + RH", exact: true }).click();

    const names = ["see", "rho", "hall"].map(
      (suffix) => `${example}_${suffix}.txt`,
    );
    for (const name of names) {
      // A slot with a file has no input, so the first input left is the next slot.
      await loadExample(page, name);
      await expect(slots(page).getByText(name)).toBeVisible();
    }

    await expect(page.getByRole("alert")).toHaveCount(0);
    for (const name of names) {
      await expect(slots(page).getByText(name)).toBeVisible();
    }
    await expect(slots(page).getByText(/^\d+ points · .* K$/)).toHaveCount(3);
    // The card shows the unit in its select; its status announces it with the summary.
    for (const unit of [/ K · V\/K$/, / K · Ω·m$/, / K · m³\/C$/]) {
      await expect(
        page.getByRole("status").filter({ hasText: unit }),
      ).toHaveCount(1);
    }
  });
}

test("a desktop example, with no header and in SI, is marked as assumed and needs no unit check", async ({
  page,
}) => {
  const name = "01_Fe2VAl09Si01_see.txt";
  const firstLine = readFileSync(`${EXAMPLES}${name}`, "utf8").split("\n")[0];
  const [temperature, seebeck] = (firstLine ?? "").trim().split(/\s+/);
  await page.goto("/fit");
  await page.getByRole("radio", { name: "S", exact: true }).click();
  await loadExample(page, name);

  const unitOfS = page.getByRole("combobox", {
    name: /^Seebeck coefficient unit/,
  });
  await expect(unitOfS).toHaveAccessibleName(
    "Seebeck coefficient unit: V/K, assumed",
  );
  await expect(page.getByText("Check the unit", { exact: true })).toHaveCount(
    0,
  );
  // The first row as the file writes it, which the real parser returns, to two decimals.
  await expect(
    page.getByText(
      new RegExp(
        `^Row 1: T ${twoDecimals(temperature)} K · S ${twoDecimals(seebeck)} V/K = `,
      ),
    ),
  ).toBeVisible();

  await unitOfS.click();
  await page.getByRole("option", { name: "V/K", exact: true }).click();
  await expect(unitOfS).toHaveAccessibleName("Seebeck coefficient unit");

  await page.getByRole("button", { name: "Hide" }).click();
  await expect(
    page.getByRole("region", { name: "Data" }).getByRole("listitem").first(),
  ).toHaveText(/^S · \d+ pts$/);
});

test("a broken file shows a specific error from the real parser", async ({
  page,
}) => {
  await page.goto("/fit");
  const good = readFileSync(`${EXAMPLES}01_Fe2VAl09Si01_see.txt`, "utf8");
  const lines = good.split("\n");
  lines[3] = "300 not-a-number";

  await page
    .locator('input[type="file"]')
    .first()
    .setInputFiles({
      name: "broken.txt",
      mimeType: "text/plain",
      buffer: Buffer.from(lines.join("\n")),
    });

  await expect(page.getByRole("alert")).toContainText("broken.txt");
  await expect(page.getByRole("alert")).toContainText("Line 4");
});

test("a ρ file in the S slot asks first, and says what its name names", async ({
  page,
}) => {
  await page.goto("/fit");
  await page
    .locator('input[type="file"]')
    .first()
    .setInputFiles(`${EXAMPLES}03_AWI32_SI_rho.txt`);

  await expect(
    page.getByText(
      "This file has no column names. Choose what its columns hold.",
      { exact: true },
    ),
  ).toBeVisible();
  await expect(page.getByText("Its name suggests Resistivity.")).toBeVisible();
  await expect(fitBadges(page)).toHaveText("Missing data: S, ρ");
});

test("the real parser refuses a negative resistivity", async ({ page }) => {
  await page.goto("/fit");
  await page
    .locator('input[type="file"]')
    .nth(1)
    .setInputFiles({
      name: "rho.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("T rho\n100 1e-5\n200 -2e-5\n300 3e-5\n"),
    });

  await expect(page.getByRole("alert")).toContainText(
    "Line 3: A resistivity below 0",
  );
});

test("a single file maps its columns through the real parser", async ({
  page,
}) => {
  await page.goto("/fit");
  await page.getByRole("tab", { name: "One table" }).click();
  const table =
    "T,S,rho\n100,1e-4,1e-5\n200,2e-4,2e-5\n300,3e-4,3e-5\n400,4e-4,4e-5\n500,5e-4,5e-5\n600,6e-4,6e-5\n";

  await page.locator('input[type="file"]').setInputFiles({
    name: "all.csv",
    mimeType: "text/plain",
    buffer: Buffer.from(table),
  });

  await expect(page.getByText("S · 6 points")).toBeVisible();
  await expect(page.getByText("ρ · 6 points")).toBeVisible();
  await expect(page.getByText("RH · not found")).toBeVisible();

  await page.getByRole("combobox", { name: "Quantity for column rho" }).click();
  await page.getByRole("option", { name: "RH", exact: true }).click();
  await expect(page.getByText("RH · 6 points")).toBeVisible();
  await expect(page.getByText("ρ · not found")).toBeVisible();

  await page.getByRole("combobox", { name: "Quantity for column T" }).click();
  await page.getByRole("option", { name: "Ignore", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText(
    "No column holds the temperature",
  );

  await page.getByRole("combobox", { name: "Quantity for column T" }).click();
  await page.getByRole("option", { name: "T", exact: true }).click();
  await expect(page.getByText("S · 6 points")).toBeVisible();

  await page.getByRole("combobox", { name: "Quantity for column rho" }).click();
  await page.getByRole("option", { name: "S", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("assigned twice");
});

test("interpolation of an example through the real API has its flags", async ({
  page,
}) => {
  await page.goto("/fit");
  // Its data run from 25 to 750 K, and the default range ends at 800 K.
  await loadExample(page, "01_Fe2VAl09Si01_see.txt");
  await expect(slots(page).getByText(/\d+ points/)).toBeVisible();

  const parsed = page.waitForResponse("**/api/parse");
  await page.getByRole("switch", { name: "Interpolate data" }).click();
  const response = await parsed;
  expect(response.ok()).toBe(true);
  const result = (await response.json()) as Schemas["ParseResponse"];
  const grid = result.interpolated.seebeck;

  if (!grid) {
    throw new Error("Missing interpolated Seebeck data");
  }
  expect(grid).toMatchObject({ range_limited: true, extrapolated: false });
  expect(Math.min(...grid.temperature_k)).toBe(50);
  expect(Math.max(...grid.temperature_k)).toBe(750);

  await expect(page.getByText("Fit range 50–800 K")).toBeVisible();
  await expect(page.getByRole("alert")).toContainText(
    "S: the measured range limits interpolation to 50–750 K",
  );

  await page.getByRole("switch", { name: "Interpolate data" }).click();

  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(slots(page).getByText("30 points · 25–750 K")).toBeVisible();
});

test("the SPB Hall mode is selectable and draws its calculated coefficient", async ({
  page,
}) => {
  await page.goto("/fit");

  await expect(bandRow(page, 2)).toBeVisible();
  await expect(
    page.getByRole("radio", { name: "S + ρ", exact: true }),
  ).toBeChecked();

  await bands(page, 1);

  const hallMode = page.getByRole("radio", {
    name: "S + ρ + RH",
    exact: true,
  });
  await hallMode.click();
  await expect(hallMode).toBeChecked();
  // S + ρ starts from a valence band, which the mode keeps; R_H of this sample is negative.
  await bandRow(page, 1)
    .getByRole("radio", { name: "CB", exact: true })
    .click();
  const level = page.getByRole("textbox", { name: "μ", exact: true });
  await level.fill("0,02");
  await level.blur();
  const calculated = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/calc") &&
      response.request().postDataJSON().fit_mode === "spb_s_rho_rh",
  );
  await loadExample(page, "01_Fe2VAl09Si01_hall.txt");
  const response = await calculated;
  expect(response.ok()).toBe(true);
  const result = (await response.json()) as Schemas["CalcResponse"];
  const hall = result.curves.hall_m3_per_c ?? [];
  expect(result.temperature_k.length).toBeGreaterThan(1);
  expect(hall).toHaveLength(result.temperature_k.length);
  expect(
    hall.every(
      (value) => value !== null && Number.isFinite(value) && value < 0,
    ),
  ).toBe(true);
  await show(page, "Hall coefficient RH(T)");
  // The fitted part, and below the fit range's 50 K the faded rest of the model (#354).
  await expect(
    chart(page).locator(".scatterlayer .trace path.js-line"),
  ).toHaveCount(2);
});

test("the real descriptions fill the parameters", async ({ page }) => {
  await page.goto("/fit");

  await expect(
    page.getByRole("textbox", { name: "m₁", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("textbox", { name: "m₂/m₁", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("textbox", { name: "μ", exact: true }),
  ).toBeVisible();
  const offset = page.getByRole("slider", { name: "Δ", exact: true });
  expect(
    Number(await offset.getAttribute("aria-valuemin")),
  ).toBeLessThanOrEqual(-3);
  expect(
    Number(await offset.getAttribute("aria-valuemax")),
  ).toBeGreaterThanOrEqual(3);
  await expectConfiguration(page, "vb_cb");
  await bands(page, 1);
  await expect(
    page.getByRole("slider", { name: "m*/mₑ", exact: true }),
  ).toHaveAttribute("aria-valuemin", "-3");
});

/** The RMSE of S is a percent of each measured value, as those of ρ and R_H. */
const RMSE_PERCENT = /^[\d,]+ %$/;

test("an example through the real API draws the curve, with its RMSE", async ({
  page,
}) => {
  await page.goto("/fit");
  await loadExample(page, "01_Fe2VAl09Si01_see.txt");

  await expect(page.getByText("RMSE, S")).toBeVisible();
  const rmse = page.getByText(RMSE_PERCENT);
  await expect(rmse).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
  const before = await rmse.textContent();

  await page.getByRole("slider", { name: "Δ" }).press("PageUp");

  await expect(rmse).not.toHaveText(before ?? "");
});

test("a zero in resistivity does not stop the real API from answering", async ({
  page,
}) => {
  await page.goto("/fit");
  await page
    .locator('input[type="file"]')
    .nth(1)
    .setInputFiles({
      name: "rho.txt",
      mimeType: "text/plain",
      buffer: Buffer.from(
        "T rho\n100 1e-5\n150 0\n200 2e-5\n250 2e-5\n300 3e-5\n350 3e-5\n",
      ),
    });

  await expect(page.getByText("RMSE, ρ")).toBeVisible();
  await expect(page.getByText("ρ: points with a value of 0")).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("the charts draw real curves through the real API", async ({ page }) => {
  await page.goto("/fit");
  await expect(page.getByRole("slider", { name: "Δ" })).toBeVisible();
  const lines = chart(page).locator(".scatterlayer .trace path.js-line");

  await show(page, "Chemical potential μ(T)");
  await expect(lines).toHaveCount(1);
  await expect(chart(page).getByText("band 2 edge (Δ)")).toBeVisible();

  await show(page, "Band contributions");
  await expect(lines).toHaveCount(3);

  await show(page, "Conductivity σ(T)");
  await expect(lines).toHaveCount(1);
  await expect(chart(page).locator(".ytitle")).toHaveText("σ, S/m");

  await bands(page, 1);
  await show(page, "Band contributions");
  await expect(chart(page).getByText("DPB only")).toBeVisible();
  await show(page, "Chemical potential μ(T)");
  await expect(lines).toHaveCount(1);
  await expect(chart(page).getByText("band edge")).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

/**
 * The net's guess for an example's Seebeck rows as the real parser reads them, every row as the
 * desktop takes them. The app no longer asks for it (#402), so the parity is the API's.
 */
const netGuess = async (page: Page, example: string) => {
  const parsed = await page.request.post("/api/parse", {
    data: {
      text: readFileSync(`${EXAMPLES}${example}_see.txt`, "utf8"),
      expected: "seebeck",
    },
  });
  expect(parsed.ok()).toBe(true);
  const { seebeck } = ((await parsed.json()) as Schemas["ParseResponse"])
    .measurements;

  if (!seebeck) {
    throw new Error(`No Seebeck data in ${example}`);
  }
  const answer = await page.request.post("/api/guess", {
    data: {
      model: "dpb",
      temperature_k: seebeck.temperature_k,
      seebeck_v_per_k: seebeck.values,
    },
  });
  expect(answer.ok()).toBe(true);

  return (await answer.json()) as Schemas["GuessFound"] | Schemas["GuessNoNet"];
};

const NO_LEGACY_GUESS = "Initial guess is not available for legacy DPB";

// From `packages/seeband_core/tests/fixtures/neural_net_references.json`, recorded on the desktop.
for (const [example, mass, gapK, fermiK] of [
  ["01_Fe2VAl09Si01", 1.57, 554, 1170],
  ["03_AWI32_SI", 1.22, 1947, -350],
] as const) {
  test(`the net's start values for ${example} match the desktop`, async ({
    page,
  }) => {
    await useLegacyRegistry(page);
    await page.goto("/fit");
    const guess = await netGuess(page, example);

    if (guess.status !== "guess") {
      throw new Error(`Expected a net guess, received ${guess.status}`);
    }
    expect(guess.start_values).toEqual({
      m_eff: mass,
      band_gap: gapK,
      fermi_energy: fermiK,
    });

    // Legacy DPB has no estimate in the app, so a file leaves its values.
    const ratio = page.getByRole("textbox", { name: "m₂/m₁", exact: true });
    const before = await ratio.inputValue();
    await loadExample(page, `${example}_see.txt`);
    await expect(slots(page).getByText(/^\d+ points/)).toBeVisible();
    await expect(ratio).toHaveValue(before);
    await expect(
      page.getByRole("button", { name: "Initial guess", exact: true }),
    ).toHaveAttribute("title", NO_LEGACY_GUESS);
  });
}

test("02_SiP has no net for its span, and keeps the desktop's values", async ({
  page,
}) => {
  await useLegacyRegistry(page);
  await page.goto("/fit");
  expect(await netGuess(page, "02_SiP")).toMatchObject({
    status: "no_net",
    reason: "temperature_span",
    last_temperature_k: 650,
  });

  await loadExample(page, "02_SiP_see.txt");
  await expect(slots(page).getByText(/^\d+ points/)).toBeVisible();
  await expect(
    page.getByRole("textbox", { name: "Eg", exact: true }),
  ).toHaveValue("0,086");
});

test("the real API draws physical explicit bands and follows the signed offset", async ({
  page,
}) => {
  await page.goto("/fit");
  await expect(page.getByRole("slider", { name: "Δ" })).toBeVisible();
  await expect(page.getByText(/^Caution: This is a sketch/)).toHaveCount(0);
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(
    chart(page, 4).locator(".js-plotly-plot .scatterlayer .trace"),
  ).toHaveCount(3);
  await expect(chart(page, 4).locator(".xtitle")).toHaveText("k");
  await expect(chart(page, 4).locator(".xtick")).toHaveCount(0);
  await expect(
    chart(page, 4).getByText("Band 1 (VB)", { exact: true }),
  ).toBeVisible();
  await expect(
    chart(page, 4).getByText("Band 2 (CB)", { exact: true }),
  ).toBeVisible();
  const answered = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/band-diagram") &&
      response.request().postDataJSON().parameters.band_offset_k > 464 &&
      response.request().postDataJSON().parameters.band_offset_k < 465,
  );
  const field = page.getByRole("textbox", { name: "Δ", exact: true });
  await field.fill("0,04");
  await field.blur();
  const response = await answered;
  const body = (await response.json()) as Schemas["BandDiagramResponse"];
  expect(response.status()).toBe(200);
  expect(body.wavevector_nm_inv.length).toBeGreaterThan(0);
  expect(response.request().postDataJSON().parameterization).toBe(
    "explicit_potential_v1",
  );
  const vb = (body.curves.band_1_energy_k ?? []).filter(
    (value): value is number => value !== null,
  );
  const cb = (body.curves.band_2_energy_k ?? []).filter(
    (value): value is number => value !== null,
  );
  expect(Math.max(...vb)).toBe(0);
  expect(vb[0]).toBeLessThan(0);
  expect(Math.min(...cb)).toBeGreaterThan(464);
  expect(cb[0]).toBeGreaterThan(Math.min(...cb));
});

/**
 * Compare the visible result with the terminal event of the same real fit. Explicit DPB and SPB
 * fit on the shared engine.
 */
const runEngineFit = async (page: Page, atBound = false) => {
  // Chromium does not retain fetch-event-stream bodies for response.text(). Read a
  // clone in the page so the application still consumes its original stream live.
  const capture = await page.evaluateHandle(() => {
    const body = new Promise<string>((resolve, reject) => {
      const originalFetch = window.fetch;
      window.fetch = (input, init) => {
        const response = originalFetch.call(window, input, init);
        const url = input instanceof Request ? input.url : String(input);

        if (new URL(url, location.href).pathname === "/api/fit") {
          window.fetch = originalFetch;
          void response.then((res) => res.clone().text()).then(resolve, reject);
        }

        return response;
      };
    });

    return { body };
  });
  await clickRun(page);
  const raw = await capture.evaluate(({ body }) => body);
  await capture.dispose();
  const last = raw
    .split(/\r?\n/)
    .filter((line) => line.startsWith("data:"))
    .at(-1);
  const event = JSON.parse(last?.slice(5) ?? "null") as FitEvent | null;

  if (event?.type !== "done") {
    throw new Error(`Expected a completed fit, received ${last}`);
  }
  const { result } = event;
  expect(result.algorithm).toBe("fit-engine-v1");
  const labels = {
    converged: "Numerically settled",
    stalled: "Numerical fit stalled",
    iteration_limit: "Iteration limit reached",
    not_determined: "Parameters not uniquely determined",
    budget_reached: "Time budget reached",
  };

  if (result.status === "failed" || result.status === "stopped") {
    throw new Error(`Fit ended with ${result.status}: ${result.message ?? ""}`);
  }
  // A converged engine fit that a bound holds says so instead.
  await expect(fitBadges(page)).toHaveText(
    atBound && result.status === "converged"
      ? "Settled at a bound"
      : labels[result.status],
  );

  return result;
};

/** D36: explicit DPB offsets span ±3 eV by default. */
const OFFSET_BOUNDS_EV = "-3 … 3";

// One after another, as the API limits the fits of a client, and all tests here are one client.
test.describe("real fits", () => {
  test.describe.configure({ mode: "serial" });

  test("a real fit can be stopped, shows the engine's outcome and resets", async ({
    page,
  }) => {
    // Allow the two independently bounded real fits to finish in sequence.
    test.setTimeout(120_000);
    await page.goto("/fit");
    await loadExample(page, "01_Fe2VAl09Si01_see.txt");
    await expect(page.getByText(/^\d+ points/)).toBeVisible();
    await loadExample(page, "01_Fe2VAl09Si01_rho.txt");
    await expect(page.getByText(/^\d+ points/)).toHaveCount(2);
    const gap = page.getByRole("textbox", { name: "Δ", exact: true });

    const badge = (text: RegExp) =>
      page.locator('[data-slot="badge"]').filter({ hasText: text });

    // The start is estimated as the data arrive.
    await expect(gap).not.toHaveValue("0,086");
    const start = await gap.inputValue();

    // Stop before the first iteration updates the initial values.
    await clickRun(page);
    await page.getByRole("button", { name: "Stop" }).click();
    await expect(badge(/^Stopped/)).toBeVisible();
    await expect(gap).toHaveValue(start);

    const expectFittedGap = async (gapK: number | null | undefined) => {
      if (gapK == null) {
        throw new Error("Fit result is missing Δ");
      }
      const displayedEv = Number((await gap.inputValue()).replace(",", "."));
      expect(displayedEv).toBeCloseTo(gapK * 8.617333262e-5, 2);
    };
    const joint = await runEngineFit(page);
    await expectFittedGap(joint.parameters.band_offset_k);
    await expect(page.getByRole("alert")).toHaveCount(0);
    // The engine refines several starts and counts no iterations, so the result panel shows no
    // iteration count, only the values the fit reached.
    const iterations = page
      .locator("dl > div")
      .filter({ hasText: "Iterations" });
    const parameters = page.getByRole("table", { name: "Parameters in use" });
    expect(joint.iterations ?? null).toBeNull();
    await expect(iterations).toHaveCount(0);
    await expect(
      parameters.getByRole("row").filter({ hasText: /^Δ/ }),
    ).toContainText(OFFSET_BOUNDS_EV);

    await page.getByRole("button", { name: "Reset" }).click();
    await expect(gap).toHaveValue("0,086");

    // Nor does the S-only fit.
    await page.getByRole("radio", { name: "S", exact: true }).click();
    await expect(gap).toHaveValue("0,086");
    const single = await runEngineFit(page);
    await expectFittedGap(single.parameters.band_offset_k);
    await expect(page.getByRole("alert")).toHaveCount(0);
    await expect(iterations).toHaveCount(0);
  });

  test("the demo goes through the real API like a file: curve, interpolation and fit", async ({
    page,
  }) => {
    test.setTimeout(120_000);
    await page.goto("/fit?demo=1");
    await expect(
      page.getByRole("button", { name: "Clear demo data" }),
    ).toBeVisible();
    await expect(
      page.locator("[data-file-slot]").getByText("Demo data"),
    ).toHaveCount(3);
    await expect(page.getByText(/^31 points/)).toHaveCount(3);
    await expect(chart(page).getByText("Measurements (demo)")).toBeVisible();

    // Its rows are sent again as text, and the real parser reads them.
    await page.getByRole("switch", { name: "Interpolate data" }).click();
    await expect(chart(page).getByText("Measurements (demo)")).toBeVisible();
    await expect(
      chart(page).getByText("Interpolated", { exact: true }),
    ).toBeVisible({
      timeout: 15_000,
    });
    await expect(page.getByRole("alert")).toHaveCount(0);
    await page.getByRole("switch", { name: "Interpolate data" }).click();

    await runEngineFit(page);
    await expect(page.getByRole("alert")).toHaveCount(0);
    await expect(page.getByText(/^Unreliable:/)).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "Clear demo data" }),
    ).toBeVisible();
  });

  test("a ZIP of a real fit holds data and curves the real parser reads again", async ({
    page,
  }) => {
    test.setTimeout(120_000);
    await page.goto("/fit?demo=1");
    await expect(
      page.getByRole("button", { name: "Clear demo data" }),
    ).toBeVisible();
    await page.getByRole("radio", { name: "S + ρ", exact: true }).click();
    await runEngineFit(page);
    await page.getByRole("link", { name: "Results", exact: true }).click();
    // The fit screen has its own Data to file, so the results page must be open first.
    await expect(
      page.getByRole("heading", { level: 1, name: "Results", exact: true }),
    ).toBeVisible();
    await page.getByRole("button", { name: "Data to file" }).click();
    await page.getByRole("radio", { name: /^ZIP, a file each/ }).click();
    const [file] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: "Download", exact: true }).click(),
    ]);
    const zip = unzipSync(new Uint8Array(readFileSync(await file.path())));
    const metadata = strFromU8(zip["metadata.txt"] ?? new Uint8Array());
    const parameters = strFromU8(zip["parameters.txt"] ?? new Uint8Array());
    const session = JSON.parse(
      strFromU8(zip["seeband-session.json"] ?? new Uint8Array()),
    ) as {
      version: number;
      content: {
        selection: {
          parameterization: string;
          bandConfiguration: string;
          netElectronDensityPerM3?: number;
          carrierType?: string;
          band1Degeneracy: number;
          band2Degeneracy: number;
        };
        parameters: Record<string, Record<string, number>>;
      };
    };
    expect(session.version).toBe(6);
    expect(session.content.selection).toMatchObject({
      parameterization: "explicit_potential_v1",
      bandConfiguration: "vb_cb",
      band1Degeneracy: 1,
      band2Degeneracy: 1,
    });
    expect(session.content.selection.netElectronDensityPerM3).toBeUndefined();
    expect(session.content.selection.carrierType).toBeUndefined();
    expect(metadata).toContain("Parameterization: explicit_potential_v1");
    expect(parameters).toContain("Representation");
    expect(parameters).toContain("explicit_potential_v1");
    expect(parameters).not.toContain("Signed net electron density n − p");
    expect(parameters).toContain("m₂/m₁");
    expect(parameters).toContain("N1, N2");
    expect(session.content.parameters.dpb_s_rho?.m1).toBe(1.4);

    for (const [name, expected, quantities] of [
      ["data/seebeck.txt", "seebeck", ["seebeck"]],
      ["data/resistivity.txt", "resistivity", ["resistivity"]],
      ["curves/fit.txt", "seebeck", ["seebeck", "resistivity"]],
    ] as const) {
      const answer = await page.request.post("/api/parse", {
        data: { text: strFromU8(zip[name] ?? new Uint8Array()), expected },
      });
      expect(answer.status(), name).toBe(200);
      const parsed = (await answer.json()) as {
        measurements: Record<string, { points: number }>;
        errors: unknown[];
      };
      expect(parsed.errors, name).toEqual([]);
      expect(Object.keys(parsed.measurements).sort(), name).toEqual(
        [...quantities].sort(),
      );
    }
    // The demo has 31 points of each.
    const again = await page.request.post("/api/parse", {
      data: {
        text: strFromU8(zip["data/seebeck.txt"] ?? new Uint8Array()),
        expected: "seebeck",
      },
    });
    expect(
      (
        (await again.json()) as {
          measurements: { seebeck: { points: number } };
        }
      ).measurements.seebeck.points,
    ).toBe(31);
  });

  test("a real fit stays inside bounds set by the user, and says so at the bound", async ({
    page,
  }) => {
    test.setTimeout(60_000);
    await page.goto("/fit?demo=1");
    await expect(
      page.getByRole("button", { name: "Clear demo data" }),
    ).toBeVisible();
    await page.getByRole("radio", { name: "S", exact: true }).click();
    const ratio = page.getByRole("textbox", { name: "m₂/m₁", exact: true });
    await ratio.fill("1,2");
    await ratio.blur();
    await page
      .getByRole("button", { name: "Hold m₂/m₁ at its value in a fit" })
      .click();
    const gap = page.getByRole("textbox", { name: "Δ", exact: true });
    await gap.fill("0,09");
    await gap.blur();
    await page.getByRole("button", { name: "Edit bounds" }).click();

    // The data were made with a gap of 800 K, so a fit is held off from there: 0.08 eV is about 928 K.
    await page.getByRole("textbox", { name: "Δ, lower bound" }).fill("0,08");
    await page.getByRole("textbox", { name: "Δ, upper bound" }).fill("0,1");
    await page.getByRole("button", { name: "Done" }).click();
    await runEngineFit(page, true);

    await expect(gap).toHaveValue("0,08");
    const row = page
      .getByRole("table", { name: "Parameters in use" })
      .getByRole("row")
      .filter({ hasText: /^Δ/ });
    await expect(row).toContainText("0,08 … 0,1");
    await expect(row.getByText("at bound")).toBeVisible();
  });
});
