import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";

export const APP_URL = process.env.SEEBAND_APP ?? "http://localhost:5173";
export const VIEWPORT = { width: 1440, height: 1000 };
export const FIT_TIMEOUT_MS = 300_000;
const SCREENSHOT_MARGIN_PX = 24;

export const EXAMPLES_DIR = fileURLToPath(
  new URL(
    "../../../../packages/seeband_core/tests/fixtures/examples/",
    import.meta.url,
  ),
);
export const EXAMPLE = {
  fe2val: "01_Fe2VAl09Si01",
  siP: "02_SiP",
  awi32: "03_AWI32_SI",
};
export const exampleFile = (example, kind) =>
  `${EXAMPLES_DIR}${example}_${kind}.txt`;

// Keyed by the file suffix of the example sets.
export const QUANTITY_LABEL = { see: "S", rho: "ρ", hall: "RH" };
export const MODE_LABEL = { S: "S", SRho: "S + ρ", SRhoRh: "S + ρ + RH" };
export const modeOf = (kinds) =>
  ({ 1: MODE_LABEL.S, 2: MODE_LABEL.SRho, 3: MODE_LABEL.SRhoRh })[kinds.length];

const UI = {
  fileInput: 'input[type="file"]',
  quantityColumn: "Quantity for column Column 2",
};

/** Chrome, or Playwright's own Chromium with SEEBAND_CHROME=0. */
export const launchBrowser = () =>
  chromium.launch(
    process.env.SEEBAND_CHROME === "0" ? {} : { channel: "chrome" },
  );

export async function loadExample(page, example, kinds) {
  for (const kind of kinds) {
    await page
      .locator(UI.fileInput)
      .first()
      .setInputFiles(exampleFile(example, kind));
    await page.getByRole("combobox", { name: UI.quantityColumn }).click();
    await page
      .getByRole("option", { name: QUANTITY_LABEL[kind], exact: true })
      .click();
    await page.getByText(`${example}_${kind}`).first().waitFor();
  }
}

/** The card section a heading belongs to. */
export const card = (page, heading) =>
  page
    .getByRole("heading", { name: heading, exact: true })
    .first()
    .locator("xpath=ancestor::section[1]");

export async function screenshotDownTo(page, element, path) {
  const box = await element.boundingBox();
  await page.screenshot({
    path,
    fullPage: true,
    clip: {
      x: 0,
      y: 0,
      width: page.viewportSize().width,
      height: Math.ceil(box.y + box.height + SCREENSHOT_MARGIN_PX),
    },
  });
}
