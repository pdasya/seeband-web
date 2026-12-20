// Takes the worked-example screenshots on the three example sets of the desktop SeeBand and prints
// every number the example pages quote: each fit's start, status, RMSEs and parameter table, and
// the Si:P fits' full-precision parameter files. The pages' numbers are copied from this output by
// hand. Needs the API on port 8000, the app on port 5173 (`pnpm --filter @seeband/web dev:api`) and
// Chrome:
//   node apps/web/scripts/capture-examples.mjs
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import {
  APP_URL,
  card,
  EXAMPLE,
  FIT_TIMEOUT_MS,
  launchBrowser,
  loadExample,
  modeOf,
  screenshotDownTo,
  VIEWPORT,
} from "./lib/fitScreen.mjs";

const OUT_DIR = fileURLToPath(
  new URL("../../site/public/examples/", import.meta.url),
);

const UI = {
  scattering: "Scattering",
  initialGuess: "Initial guess",
  parametersCard: "Parameters",
  runFit: "Run fit",
  stop: "Stop",
  editBounds: "Edit bounds",
  boundsDone: "Done",
  lowerBound: (symbol) => `${symbol}, lower bound`,
  upperBound: (symbol) => `${symbol}, upper bound`,
  parametersToFile: "Parameters to file",
  textFormat: /^Text/,
  download: "Download",
  chart: (number) => `Chart ${number}`,
};
const SCATTERING = {
  acousticPhonons: "Acoustic phonons",
  ionizedImpurities: "Ionized impurities",
  alloyDisorder: "Alloy disorder",
};
const FIT_PATH = "/api/fit";
const RMSE_TEXT = /^RMSE \d/;
const NOTE_TEXT = /^(Unreliable|Caution):/;
const STOP_APPEARS_MS = 5000;
const LOAD_SETTLE_MS = 1500;
const SCATTERING_SETTLE_MS = 800;
const GUESS_SETTLE_MS = 1500;
const RESULT_DRAW_MS = 1500;
const EDIT_SETTLE_MS = 1500;

// Si:P with E_g allowed up to 1.5 eV, after the paper's gap; values as typed, with a decimal comma.
const SIP_WIDE_BOUNDS = [
  ["E_g", "0,5", "1,5"],
  ["E_F", "-1,5", "1,6"],
];
const SIP_MASS_RATIO = "0,74";
const SIP_GAP_EV = "1,08";
// 6 K into the conduction band; the field shows 1,08.
const SIP_FERMI_IN_BAND_EV = "1,0805";
const SIP_OTHER_FERMI_STARTS_EV = ["1,08", "1,09"];

// The fit screen opens on two bands, which is DPB.
async function newFitScreen(browser) {
  const page = await browser.newPage({
    viewport: VIEWPORT,
    acceptDownloads: true,
  });
  await page.goto(`${APP_URL}/fit`);
  return page;
}

async function load(page, example, kinds) {
  await page.getByRole("radio", { name: modeOf(kinds), exact: true }).click();
  await loadExample(page, example, kinds);
  await page.waitForTimeout(LOAD_SETTLE_MS);
}

/** With `guess`, starts from the neural net's estimate, which must exist. */
async function chooseScattering(page, name, guess) {
  await page.getByRole("combobox", { name: UI.scattering }).click();
  await page.getByRole("option", { name: new RegExp(`^${name}`) }).click();
  await page.waitForTimeout(SCATTERING_SETTLE_MS);
  if (!guess) return;
  const button = page.getByRole("button", { name: UI.initialGuess });
  if (!(await button.isEnabled())) {
    throw new Error(`No neural-net start for ${name}`);
  }
  await button.click();
  await page.waitForTimeout(GUESS_SETTLE_MS);
}

/** The parameter fields' names and values, read from the card's accessibility tree. */
async function startValues(page) {
  const snapshot = await card(page, UI.parametersCard).ariaSnapshot();
  return snapshot
    .split("\n")
    .filter((line) => line.includes("textbox"))
    .map((line) => line.replace(/^\s*- textbox /, "").replace(/\s+/g, " "))
    .join(" ; ");
}

const oneLine = (text) => text.replace(/\s+/g, " ");

/** Prints the start and what the screen says of the fit. Waits for the answer, as a fast fit can
 * end before Stop shows. */
async function runFit(page, label) {
  console.log(`== ${label}`);
  console.log(`start: ${await startValues(page)}`);
  const answered = page.waitForResponse(
    (response) =>
      response.url().endsWith(FIT_PATH) &&
      response.request().method() === "POST",
    { timeout: FIT_TIMEOUT_MS },
  );
  await page.getByRole("button", { name: UI.runFit }).click();
  await answered;
  const stop = page.getByRole("button", { name: UI.stop });
  await stop
    .waitFor({ state: "visible", timeout: STOP_APPEARS_MS })
    .catch(() => {});
  await stop.waitFor({ state: "detached", timeout: FIT_TIMEOUT_MS });
  await page.waitForTimeout(RESULT_DRAW_MS);

  const badges = await page.locator('[data-slot="badge"]').allInnerTexts();
  const rmse = await page.getByText(RMSE_TEXT).allInnerTexts();
  const notes = await page.getByText(NOTE_TEXT).allInnerTexts();
  const rows = await page
    .locator("table")
    .first()
    .locator("tbody tr")
    .allInnerTexts();
  console.log(`status: ${badges.join(", ")} | ${rmse.join(" ")}`);
  console.log(rows.map(oneLine).join(" ; "));
  for (const note of notes) console.log(`note: ${oneLine(note)}`);
}

async function printParameterFile(page) {
  await page.getByRole("button", { name: UI.parametersToFile }).click();
  await page.getByRole("radio", { name: UI.textFormat }).click();
  const download = page.waitForEvent("download");
  await page
    .getByRole("dialog", { name: UI.parametersToFile, exact: true })
    .getByRole("button", { name: UI.download, exact: true })
    .click();
  const text = readFileSync(await (await download).path(), "utf8");
  console.log(text.trim().replace(/^/gm, "  "));
}

async function screenshotDownToChart(page, chartNumber, name) {
  const chart = page.getByRole("region", { name: UI.chart(chartNumber) });
  await screenshotDownTo(page, chart, OUT_DIR + name);
}

async function typeValue(page, symbol, value) {
  const field = page
    .getByRole("textbox", { name: new RegExp(`^${symbol}`) })
    .first();
  await field.click();
  await field.fill(value);
  await field.press("Enter");
}

async function widenSiPBounds(page, fermiEnergyEv) {
  await page.getByRole("button", { name: UI.editBounds }).click();
  const dialog = page.getByRole("dialog");
  for (const [symbol, lower, upper] of SIP_WIDE_BOUNDS) {
    await dialog
      .getByRole("textbox", { name: UI.lowerBound(symbol), exact: true })
      .fill(lower);
    await dialog
      .getByRole("textbox", { name: UI.upperBound(symbol), exact: true })
      .fill(upper);
  }
  await dialog.getByRole("button", { name: UI.boundsDone }).click();
  await dialog.waitFor({ state: "hidden" });
  await typeValue(page, "m₂/m₁", SIP_MASS_RATIO);
  await typeValue(page, "E_g", SIP_GAP_EV);
  await typeValue(page, "E_F", fermiEnergyEv);
  await page.waitForTimeout(EDIT_SETTLE_MS);
}

// The net has no start for ionized impurities, so that fit starts from the values held then.
async function fitEachScattering(page, label, order) {
  for (const name of order) {
    await chooseScattering(page, name, name !== SCATTERING.ionizedImpurities);
    await runFit(page, `${label}, ${name}`);
  }
}

async function captureFe2Val(browser) {
  const page = await newFitScreen(browser);
  await load(page, EXAMPLE.fe2val, ["see", "rho"]);
  await fitEachScattering(page, "Fe2VAl S + ρ", [
    SCATTERING.alloyDisorder,
    SCATTERING.ionizedImpurities,
    SCATTERING.acousticPhonons,
  ]);
  await screenshotDownToChart(page, 2, "fe2val.png");
  await page.close();
}

// No neural net covers Si:P's range.
async function captureSiPDefault(browser) {
  const page = await newFitScreen(browser);
  await load(page, EXAMPLE.siP, ["see", "rho"]);
  await runFit(page, "Si:P S + ρ, default bounds");
  await screenshotDownToChart(page, 2, "sip-default.png");
  await page.close();
}

async function captureSiPWide(browser, kinds) {
  const page = await newFitScreen(browser);
  await load(page, EXAMPLE.siP, kinds);
  await widenSiPBounds(page, SIP_FERMI_IN_BAND_EV);
  await runFit(page, `Si:P ${modeOf(kinds)}, gap up to 1.5 eV`);
  if (kinds.includes("hall"))
    await screenshotDownToChart(page, 3, "sip-hall.png");
  // After the screenshot, as the export dialog scrolls the page.
  await printParameterFile(page);
  await page.close();
}

async function captureSiPOtherStart(browser, fermiEnergyEv) {
  const kinds = ["see", "rho", "hall"];
  const page = await newFitScreen(browser);
  await load(page, EXAMPLE.siP, kinds);
  await widenSiPBounds(page, fermiEnergyEv);
  await runFit(
    page,
    `Si:P ${modeOf(kinds)}, gap up to 1.5 eV, E_F from ${fermiEnergyEv} eV`,
  );
  await page.close();
}

async function captureAwi32(browser) {
  const page = await newFitScreen(browser);
  await load(page, EXAMPLE.awi32, ["see", "rho", "hall"]);
  await fitEachScattering(page, "AWI32 S + ρ + R_H", [
    SCATTERING.acousticPhonons,
    SCATTERING.ionizedImpurities,
    SCATTERING.alloyDisorder,
  ]);
  await screenshotDownToChart(page, 3, "awi32.png");
  await page.close();
}

const browser = await launchBrowser();
try {
  await captureFe2Val(browser);
  await captureSiPDefault(browser);
  await captureSiPWide(browser, ["see", "rho"]);
  await captureSiPWide(browser, ["see", "rho", "hall"]);
  for (const start of SIP_OTHER_FERMI_STARTS_EV) {
    await captureSiPOtherStart(browser, start);
  }
  await captureAwi32(browser);
} finally {
  await browser.close();
}
