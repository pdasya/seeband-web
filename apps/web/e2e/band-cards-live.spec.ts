import type { Page } from "@playwright/test";

import { bands } from "./support/bands";
import { expect, test } from "./support/test";

test.skip(
  !process.env.SEEBAND_API_TARGET,
  "Requires the real API via SEEBAND_API_TARGET",
);

interface Store {
  getState: () => {
    selection: { fitMode: string | null };
    parameters: Record<string, Record<string, number> | undefined>;
    setParameter: (mode: string, name: string, value: number) => void;
  };
}

const store = async (page: Page) =>
  page.evaluate(async () => {
    const path = "/src/entities/session/model/store.ts";
    const { useSessionStore } = (await import(/* @vite-ignore */ path)) as {
      useSessionStore: Store;
    };
    const state = useSessionStore.getState();
    const mode = state.selection.fitMode ?? "";

    return { mode, values: state.parameters[mode] ?? {} };
  });

const setValues = (page: Page, values: Record<string, number>) =>
  page.evaluate(async (entries) => {
    const path = "/src/entities/session/model/store.ts";
    const { useSessionStore } = (await import(/* @vite-ignore */ path)) as {
      useSessionStore: Store;
    };
    const state = useSessionStore.getState();
    const mode = state.selection.fitMode ?? "";
    for (const [name, value] of entries) {
      state.setParameter(mode, name, value);
    }
  }, Object.entries(values));

const typeOf = (page: Page, band: number) =>
  page
    .getByRole("radiogroup", { name: `Band ${String(band)} type` })
    .getByRole("radio", { checked: true });

// VB₁ at 0, CB₂ 1000 K above, VB₃ 1400 K below; E_F 200 K above band 1's edge.
const THREE = {
  fermi_energy: 200,
  "b1.mass_me": 0.5,
  "b2.edge_offset_k": 1000,
  "b2.mass_ratio": 2,
  "b2.weight": 3,
  "b3.edge_offset_k": -1400,
  "b3.mass_ratio": 4,
  "b3.weight": 6,
};

const threeBands = async (page: Page) => {
  await page.goto("/fit");
  await bands(page, 3);
  await expect(typeOf(page, 3)).toHaveAccessibleName("VB");
  await setValues(page, THREE);
};

test("removing band 2 of three makes band 3 band 2, with its own values", async ({
  page,
}) => {
  await threeBands(page);
  await page.getByRole("button", { name: "Remove band 2" }).click();
  await expect(page.getByRole("region", { name: /^Band \d$/ })).toHaveCount(2);
  await expect(typeOf(page, 2)).toHaveAccessibleName("VB");
  const { mode, values } = await store(page);
  expect(mode).toMatch(/^dpb_/);
  expect(values).toMatchObject({
    fermi_energy: 200,
    m1: 0.5,
    band_offset_k: -1400,
    mass_ratio: 4,
    B: 6,
  });
});

test("removing band 1 asks first, then measures every energy from the new band 1", async ({
  page,
}) => {
  await threeBands(page);
  await page.getByRole("button", { name: "Remove band 1" }).click();
  const dialog = page.getByRole("alertdialog");
  // CB₂ and VB₃ are left, and explicit DPB puts the valence band first.
  await expect(dialog).toContainText(
    "Band 3 becomes the reference band. Energies are re-measured from its edge.",
  );
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("region", { name: /^Band \d$/ })).toHaveCount(3);

  await page.getByRole("button", { name: "Remove band 1" }).click();
  await dialog.getByRole("button", { name: "Remove band" }).click();
  await expect(page.getByRole("region", { name: /^Band \d$/ })).toHaveCount(2);
  await expect(typeOf(page, 1)).toHaveAccessibleName("VB");
  await expect(typeOf(page, 2)).toHaveAccessibleName("CB");
  const { values } = await store(page);
  expect(values).toMatchObject({
    fermi_energy: 200 + 1400,
    band_offset_k: 1000 + 1400,
    m1: 2,
    mass_ratio: 0.5,
    B: 0.5,
  });
});
