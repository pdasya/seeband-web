// Takes the user guide's screenshots on the Fe2VAl0.9Si0.1 example and prints the Result panels
// and the Results page, whose numbers the guide quotes. Needs the API on port 8000, the app on
// port 5173 (`pnpm --filter @seeband/web dev:api`) and Chrome:
//   node apps/web/scripts/capture-guide.mjs
import { fileURLToPath } from "node:url";

import {
  APP_URL,
  card,
  EXAMPLE,
  FIT_TIMEOUT_MS,
  launchBrowser,
  loadExample,
  MODE_LABEL,
  screenshotDownTo,
  VIEWPORT,
} from "./lib/fitScreen.mjs";

const OUT_DIR = fileURLToPath(
  new URL("../../site/public/guide/", import.meta.url),
);

const UI = {
  runFit: "Run fit",
  assumptionsDialog: "Accept the fit assumptions",
  acceptAndRun: "Accept and run fit",
  removeBand2: "Remove band 2",
  conductionBand: "CB",
  hideData: "Hide",
  holdM1: "Hold m₁ at its value in a fit",
  minTemperature: "T min, K",
  maxTemperature: "T max, K",
  resultHeading: "Result",
  resultsLink: "Results",
  dataCard: "Data",
  modelCard: "Model",
  parametersCard: "Fit parameters",
  additionalGraphs: "Additional graphs",
  chart: (number) => `Chart ${number}`,
};
const FINAL_STATUSES = [
  "Numerically settled",
  "Settled at a bound",
  "Numerical fit stalled",
  "Parameters not uniquely determined",
  "Iteration limit reached",
  "Time budget reached",
  "Failed",
];
const FINAL_STATUS = new RegExp(`^(${FINAL_STATUSES.join("|")})`);
// Time for the charts to draw after their values change, before a screenshot.
const RESULT_DRAW_MS = 1500;
const CARDS_SETTLE_MS = 2000;
const RESULTS_PAGE_DRAW_MS = 4000;

const SPB_RANGE_K = ["5", "240"];
const DPB_RANGE_K = ["50", "800"];

const SCREENSHOT = {
  spb: "spb-seebeck-fit.png",
  data: "data.png",
  model: "model.png",
  dpb: "dpb-fit.png",
  results: "results.png",
  additionalGraphs: "additional-graphs.png",
};
const outPath = (name) => OUT_DIR + name;

async function newFitScreen(browser) {
  const page = await browser.newPage({ viewport: VIEWPORT });
  await page.goto(`${APP_URL}/fit`);
  return page;
}

async function setFitRange(page, [lowK, highK]) {
  for (const [name, value] of [
    [UI.minTemperature, lowK],
    [UI.maxTemperature, highK],
  ]) {
    const field = page.getByRole("textbox", { name, exact: true });
    await field.fill(value);
    await field.press("Enter");
  }
}

/** Waits for the final status, as a fast fit can end before its Stop button shows. */
async function runFit(page) {
  await page.getByRole("button", { name: UI.runFit }).click();
  const accept = page
    .getByRole("dialog", { name: UI.assumptionsDialog })
    .getByRole("button", { name: UI.acceptAndRun });
  const ended = page
    .locator('[data-slot="badge"]')
    .filter({ hasText: FINAL_STATUS })
    .first();
  await accept.or(ended).first().waitFor({ timeout: FIT_TIMEOUT_MS });
  if (await accept.isVisible()) await accept.click();
  await ended.waitFor({ timeout: FIT_TIMEOUT_MS });
  await page
    .getByRole("heading", { name: UI.resultHeading, exact: true })
    .waitFor();
  await page.waitForTimeout(RESULT_DRAW_MS);
}

async function printCard(page, heading) {
  const text = await card(page, heading).innerText();
  console.log(`--- ${heading}\n${text}\n`);
}

// One band, S only: band 2 removed and band 1 a conduction band, as S < 0.
async function captureSpb(browser) {
  const page = await newFitScreen(browser);
  await loadExample(page, EXAMPLE.fe2val, ["see"]);
  await page.getByRole("button", { name: UI.removeBand2 }).click();
  await page
    .getByRole("radio", { name: UI.conductionBand, exact: true })
    .click();
  await page.getByRole("radio", { name: MODE_LABEL.S, exact: true }).click();
  await setFitRange(page, SPB_RANGE_K);
  await page.getByRole("button", { name: UI.hideData }).click();
  await runFit(page);
  await printCard(page, UI.resultHeading);
  await screenshotDownTo(
    page,
    page.getByRole("region", { name: UI.chart(1) }),
    outPath(SCREENSHOT.spb),
  );
  await page.close();
}

// Two bands, S + ρ + R_H, with m₁ released so that R_H sets it.
async function captureDpb(browser) {
  const page = await newFitScreen(browser);
  await page
    .getByRole("radio", { name: MODE_LABEL.SRhoRh, exact: true })
    .click();
  await loadExample(page, EXAMPLE.fe2val, ["see", "rho", "hall"]);
  await setFitRange(page, DPB_RANGE_K);
  const hold = page.getByRole("button", { name: UI.holdM1 });
  if ((await hold.getAttribute("aria-pressed")) === "true") await hold.click();
  await page.waitForTimeout(CARDS_SETTLE_MS);
  await card(page, UI.dataCard).screenshot({ path: outPath(SCREENSHOT.data) });
  await page.getByRole("button", { name: UI.hideData }).click();
  await card(page, UI.modelCard).screenshot({
    path: outPath(SCREENSHOT.model),
  });
  await runFit(page);
  await printCard(page, UI.resultHeading);
  await page.screenshot({ path: outPath(SCREENSHOT.dpb), fullPage: true });

  await page.getByRole("link", { name: UI.resultsLink, exact: true }).click();
  await page.getByRole("heading", { level: 1, name: UI.resultsLink }).waitFor();
  await page.waitForTimeout(RESULTS_PAGE_DRAW_MS);
  console.log(
    `--- ${UI.resultsLink}\n${await page.locator("main").innerText()}\n`,
  );
  await screenshotDownTo(
    page,
    card(page, UI.parametersCard),
    outPath(SCREENSHOT.results),
  );
  await page
    .getByRole("region", { name: UI.additionalGraphs })
    .screenshot({ path: outPath(SCREENSHOT.additionalGraphs) });
  await page.close();
}

const browser = await launchBrowser();
try {
  await captureSpb(browser);
  await captureDpb(browser);
} finally {
  await browser.close();
}
