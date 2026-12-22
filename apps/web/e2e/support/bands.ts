import { expect, type Page } from "@playwright/test";

const rows = (page: Page) =>
  page.getByRole("radiogroup", { name: /^Band \d type$/ });

/** The type choice of band `band`, which shows that many bands are chosen. */
export const bandRow = (page: Page, band: number) =>
  page.getByRole("radiogroup", { name: `Band ${String(band)} type` });

/** Adds bands, or removes the last, until there are `count`: 1 is SPB or SKB, 2 DPB and 3 TPB. */
export const bands = async (page: Page, count: number) => {
  // A change of model renders in more than one step, so each try reads the rows again.
  await expect(async () => {
    const now = await rows(page).count();

    if (now === count) {
      return;
    }
    await page
      .getByRole("button", {
        name: now < count ? "Add band" : `Remove band ${String(now)}`,
      })
      .click({ timeout: 2000 });
    // A removal that makes another band the reference asks first.
    const confirm = page.getByRole("alertdialog");

    if (await confirm.isVisible()) {
      await confirm.getByRole("button", { name: "Remove band" }).click();
    }
    await expect(rows(page)).toHaveCount(count, { timeout: 1000 });
  }).toPass({ timeout: 15000 });
};

type Configuration = "vb_vb" | "vb_cb" | "cb_cb";

const typeOf = (configuration: Configuration, band: 1 | 2) =>
  configuration.split("_")[band - 1] === "vb" ? "VB" : "CB";

/** Sets the two bands' types in an order explicit DPB allows: VB before CB. */
export const configure = async (page: Page, configuration: Configuration) => {
  const first = typeOf(configuration, 1);
  const second = typeOf(configuration, 2);
  const order: [number, string][] =
    first === "VB"
      ? [
          [1, first],
          [2, second],
        ]
      : [
          [2, second],
          [1, first],
        ];
  for (const [band, type] of order) {
    await bandRow(page, band)
      .getByRole("radio", { name: type, exact: true })
      .click();
  }
};

export const expectConfiguration = async (
  page: Page,
  configuration: Configuration,
) => {
  for (const band of [1, 2] as const) {
    await expect(
      bandRow(page, band).getByRole("radio", {
        name: typeOf(configuration, band),
        exact: true,
      }),
    ).toBeChecked();
  }
};
