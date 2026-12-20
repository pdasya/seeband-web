// Steps the E_F slider on the running fit screen and times how long a user waits for the charts
// (FS12, #56): from the change of the values to the first frame after the last chart drew them.
// The app must run with `?timing`, which turns on its User Timing entries. Needs Chrome.
//   node apps/web/scripts/measure-latency.mjs --app https://seeband.example --label home
// Prints one JSON line per mode. A step that does not settle fails the run, as dropping it would
// hide exactly the slow cases.
import { cpus, platform, release } from "node:os";
import { parseArgs } from "node:util";

import { chromium } from "@playwright/test";

import { wholeNumberOption, withoutTrailingSlash } from "./lib/cli.mjs";
import {
  EXAMPLE,
  loadExample,
  MODE_LABEL,
  VIEWPORT,
} from "./lib/fitScreen.mjs";
import { ascending, percentile, percentileInterval } from "./lib/stats.mjs";

const FILES_OF_MODE = {
  [MODE_LABEL.S]: ["see"],
  [MODE_LABEL.SRhoRh]: ["see", "rho", "hall"],
};

const { values: options } = parseArgs({
  options: {
    app: { type: "string", default: "http://localhost:5173" },
    mode: { type: "string", multiple: true },
    steps: { type: "string", default: "300" },
    // Pause after a step settles, before the next key.
    "think-ms": { type: "string", default: "300" },
    "settle-timeout-ms": { type: "string", default: "30000" },
    label: { type: "string", default: "" },
  },
});
const APP_URL = withoutTrailingSlash(options.app);
const STEPS = wholeNumberOption(options, "steps", 1);
const THINK_MS = wholeNumberOption(options, "think-ms", 0);
const SETTLE_TIMEOUT_MS = wholeNumberOption(options, "settle-timeout-ms", 1);
const MODES = options.mode ?? Object.keys(FILES_OF_MODE);
for (const mode of MODES) {
  if (!(mode in FILES_OF_MODE)) {
    const known = Object.keys(FILES_OF_MODE).join(", ");
    throw new Error(`--mode must be one of ${known}, not ${mode}`);
  }
}

// The fit screen opens on two bands, which is DPB.
const MODEL_LABEL = "DPB";
const UI = { fermiSlider: "EF" };
const ENTRY_PREFIX = "seeband:";
const PAINT_SUFFIX = ":change-to-paint";
const FAILED_SUFFIX = ":failed";
const PAINT_ENTRY = new RegExp(`^${ENTRY_PREFIX}(chart:[^:]+)${PAINT_SUFFIX}$`);
const FIRST_DRAW_WAIT_MS = 3000;
const SETTLE_POLL_MS = 20;
// Up and back, so that E_F stays near its start.
const STEPS_EACH_WAY = 10;
const MEDIAN = 50;
const P95 = 95;

// Both run in the page, so they get everything they need as an argument.
const readEntries = (prefix) =>
  performance
    .getEntriesByType("measure")
    .filter(({ name }) => name.startsWith(prefix))
    .map(({ name, duration }) => ({ name, duration }));

/** The entries since `seen`, once every chart has painted the step, else null. */
function entriesOnceAllPainted({ seen, charts, prefix, paint }) {
  const entries = performance
    .getEntriesByType("measure")
    .filter(({ name }) => name.startsWith(prefix))
    .slice(seen);
  const painted = new Set(
    entries
      .map(({ name }) => new RegExp(paint).exec(name)?.[1])
      .filter(Boolean),
  );
  return charts.every((chart) => painted.has(chart))
    ? entries.map(({ name, duration }) => ({ name, duration }))
    : null;
}

async function openFitScreen(browser, mode) {
  const page = await browser.newPage({ viewport: VIEWPORT });
  await page.goto(`${APP_URL}/fit?timing`);
  await page.getByRole("radio", { name: mode, exact: true }).click();
  await loadExample(page, EXAMPLE.fe2val, FILES_OF_MODE[mode]);
  return page;
}

/** The charts on screen: those that paint after a probe step, as charts of an earlier mode may
 * have drawn before and are gone. */
async function chartsOnScreen(page, slider) {
  await page.waitForTimeout(FIRST_DRAW_WAIT_MS);
  const before = (await page.evaluate(readEntries, ENTRY_PREFIX)).length;
  await slider.focus();
  await slider.press("ArrowRight");
  await page.waitForTimeout(FIRST_DRAW_WAIT_MS);
  await slider.press("ArrowLeft");
  await page.waitForTimeout(FIRST_DRAW_WAIT_MS);
  const charts = new Set(
    (await page.evaluate(readEntries, ENTRY_PREFIX))
      .slice(before)
      .map(({ name }) => PAINT_ENTRY.exec(name)?.[1])
      .filter(Boolean),
  );
  if (charts.size === 0) {
    throw new Error("No chart was timed: is this app built with timing?");
  }
  return [...charts];
}

async function measure(page, slider, mode, charts) {
  const settleMs = [];
  let failedRequests = 0;
  let seen = (await page.evaluate(readEntries, ENTRY_PREFIX)).length;
  await slider.focus();
  for (let step = 0; step < STEPS; step += 1) {
    const goingUp = step % (2 * STEPS_EACH_WAY) < STEPS_EACH_WAY;
    await slider.press(goingUp ? "ArrowRight" : "ArrowLeft");
    const fresh = await page
      .waitForFunction(
        entriesOnceAllPainted,
        { seen, charts, prefix: ENTRY_PREFIX, paint: PAINT_ENTRY.source },
        { timeout: SETTLE_TIMEOUT_MS, polling: SETTLE_POLL_MS },
      )
      .then((handle) => handle.jsonValue())
      .catch(() => {
        throw new Error(
          `Step ${step + 1} of ${mode} did not settle in ${SETTLE_TIMEOUT_MS} ms`,
        );
      });
    seen += fresh.length;
    failedRequests += fresh.filter(({ name }) =>
      name.endsWith(FAILED_SUFFIX),
    ).length;
    const paints = fresh.filter(({ name }) => name.endsWith(PAINT_SUFFIX));
    settleMs.push(Math.max(...paints.map(({ duration }) => duration)));
    await page.waitForTimeout(THINK_MS);
  }
  return { settleMs: ascending(settleMs), failedRequests };
}

const browser = await chromium.launch({ channel: "chrome" });
try {
  const environment = {
    chrome: browser.version(),
    headless: true,
    os: `${platform()} ${release()}`,
    cpu: cpus()[0]?.model ?? "unknown",
  };
  for (const mode of MODES) {
    const page = await openFitScreen(browser, mode);
    const slider = page.getByRole("slider", { name: UI.fermiSlider });
    await slider.waitFor();
    const charts = await chartsOnScreen(page, slider);
    const { settleMs, failedRequests } = await measure(
      page,
      slider,
      mode,
      charts,
    );
    console.log(
      JSON.stringify({
        label: options.label,
        app: APP_URL,
        mode: `${MODEL_LABEL} ${mode}`,
        charts,
        steps: STEPS,
        failed_requests: failedRequests,
        valid: failedRequests === 0,
        settle_p50_ms: Math.round(percentile(settleMs, MEDIAN)),
        settle_p95_ms: Math.round(percentile(settleMs, P95)),
        settle_p95_ci_ms: percentileInterval(settleMs, P95),
        settle_max_ms: Math.round(settleMs.at(-1)),
        ...environment,
      }),
    );
    await page.close();
  }
} finally {
  await browser.close();
}
