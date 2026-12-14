// Takes the site's user guide screenshots from the running app, on the Fe2VAl0.9Si0.1 example of
// the desktop SeeBand, and prints the Result panels and the results page, whose numbers the guide
// quotes. It needs the API on port 8000, the app on port 5173 (`pnpm --filter
// @seeband/web dev:api`) and Chrome:
//   node apps/web/scripts/capture-guide.mjs
// The images go to apps/site/public/guide. The numbers the guide quotes come from the same runs.
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";

const APP = process.env.SEEBAND_APP ?? "http://localhost:5173";
const EXAMPLES = fileURLToPath(
  new URL(
    "../../../packages/seeband_core/tests/fixtures/examples/",
    import.meta.url,
  ),
);
const OUT = fileURLToPath(new URL("../../site/public/guide/", import.meta.url));
const QUANTITY = { see: "S", rho: "ρ", hall: "RH" };

async function load(page, kinds) {
  for (const kind of kinds) {
    await page
      .locator('input[type="file"]')
      .first()
      .setInputFiles(`${EXAMPLES}01_Fe2VAl09Si01_${kind}.txt`);
    await page
      .getByRole("combobox", { name: "Quantity for column Column 2" })
      .click();
    await page
      .getByRole("option", { name: QUANTITY[kind], exact: true })
      .click();
    await page
      .getByText("01_Fe2VAl09Si01_" + kind)
      .first()
      .waitFor();
  }
}

/** Runs a fit and waits for its end: the status the fit ended with, as a fast fit can end before
 * its Stop button is seen. */
async function runFit(page) {
  await page.getByRole("button", { name: "Run fit" }).click();
  // The first fit asks to accept the bounds and multiplicities it assumes.
  const accept = page
    .getByRole("dialog", { name: "Accept the fit assumptions" })
    .getByRole("button", { name: "Accept and run fit" });
  const ended = page
    .locator('[data-slot="badge"]')
    .filter({
      hasText:
        /^(Numerically settled|Settled at a bound|Numerical fit stalled|Parameters not uniquely determined|Iteration limit reached|Time budget reached|Failed)/,
    })
    .first();
  await accept.or(ended).first().waitFor({ timeout: 300_000 });
  if (await accept.isVisible()) await accept.click();
  await ended.waitFor({ timeout: 300_000 });
  await page.getByRole("heading", { name: "Result", exact: true }).waitFor();
  await page.waitForTimeout(1500);
}

/** A screenshot of the page from its top down to the bottom of `below`. */
async function upTo(page, below, path) {
  const box = await below.boundingBox();
  await page.screenshot({
    path: OUT + path,
    clip: {
      x: 0,
      y: 0,
      width: page.viewportSize().width,
      height: Math.ceil(box.y + box.height + 24),
    },
  });
}

/** The section, a card on screen, that a heading heads. */
const card = (page, heading) =>
  page
    .getByRole("heading", { name: heading, exact: true })
    .first()
    .locator("xpath=ancestor::section[1]");

// SEEBAND_CHROME=0 uses Playwright's own Chromium, where Chrome is not installed.
const browser = await chromium.launch(
  process.env.SEEBAND_CHROME === "0" ? {} : { channel: "chrome" },
);
const viewport = { width: 1440, height: 1000 };

/** What a panel says, for the numbers the guide quotes. */
async function report(page, heading) {
  const text = await card(page, heading).innerText();
  console.log(`--- ${heading}\n${text}\n`);
}

/** Sets the fit range, as Model's T min and T max. */
async function range(page, low, high) {
  for (const [name, value] of [
    ["T min, K", low],
    ["T max, K", high],
  ]) {
    await page.getByRole("textbox", { name, exact: true }).fill(value);
    await page.getByRole("textbox", { name, exact: true }).press("Enter");
  }
}

try {
  // One band, S only, on 5-240 K: band 2 removed and band 1 a conduction band, as S < 0.
  {
    const page = await browser.newPage({ viewport });
    await page.goto(`${APP}/fit`);
    await load(page, ["see"]);
    await page.getByRole("button", { name: "Remove band 2" }).click();
    await page.getByRole("radio", { name: "CB", exact: true }).click();
    await page.getByRole("radio", { name: "S", exact: true }).click();
    await range(page, "5", "240");
    await page.getByRole("button", { name: "Hide" }).click();
    await runFit(page);
    await report(page, "Result");
    await upTo(
      page,
      page.getByRole("region", { name: "Chart 1" }),
      "spb-seebeck-fit.png",
    );
    await page.close();
  }

  // Two bands, S + ρ + R_H, on 50-800 K with m₁ released so that R_H sets it.
  {
    const page = await browser.newPage({ viewport });
    await page.goto(`${APP}/fit`);
    await page.getByRole("radio", { name: "S + ρ + RH", exact: true }).click();
    await load(page, ["see", "rho", "hall"]);
    await range(page, "50", "800");
    const hold = page.getByRole("button", {
      name: "Hold m₁ at its value in a fit",
    });
    if ((await hold.getAttribute("aria-pressed")) === "true")
      await hold.click();
    await page.waitForTimeout(2000);
    await card(page, "Data").screenshot({ path: OUT + "data.png" });
    await page.getByRole("button", { name: "Hide" }).click();
    await card(page, "Model").screenshot({ path: OUT + "model.png" });
    await runFit(page);
    await report(page, "Result");
    await page.screenshot({ path: OUT + "dpb-fit.png", fullPage: true });

    await page.getByRole("link", { name: "Results", exact: true }).click();
    await page.getByRole("heading", { level: 1, name: "Results" }).waitFor();
    await page.waitForTimeout(4000);
    console.log(`--- Results\n${await page.locator("main").innerText()}\n`);
    await upTo(page, card(page, "Fit parameters"), "results.png");
    await page
      .getByRole("region", { name: "Additional graphs" })
      .screenshot({ path: OUT + "additional-graphs.png" });
    await page.close();
  }
} finally {
  await browser.close();
}
