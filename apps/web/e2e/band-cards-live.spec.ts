import type { Page } from "@playwright/test";
import type { PlotlyHTMLElement } from "plotly.js";

import { bands } from "./support/bands";
import { chart, show } from "./support/fit-screen";
import { expect, test } from "./support/test";

test.skip(
  !process.env.SEEBAND_API_TARGET,
  "Requires the real API via SEEBAND_API_TARGET",
);

interface Store {
  getState: () => {
    selection: { fitMode: string | null };
    parameters: Record<string, Record<string, number> | undefined>;
    setParameter: (
      mode: string,
      name: string,
      value: number,
      modes: never[],
    ) => void;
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
      state.setParameter(mode, name, value, []);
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

/** Read the data owned by the rendered Plotly graph, rather than React state or API answers. */
const traces = async (page: Page, index: number, mode: "lines" | "markers") =>
  chart(page, index)
    .locator(".js-plotly-plot")
    .evaluate((element, wanted) => {
      const graph = element as PlotlyHTMLElement;

      return graph.data
        .filter((trace) => "mode" in trace && trace.mode === wanted)
        .map((trace) => ({
          x: "x" in trace ? Array.from(trace.x as number[]) : [],
          y: "y" in trace ? Array.from(trace.y as (number | null)[]) : [],
        }));
    }, mode);

const expectCurves = async (page: Page) => {
  for (const index of [1, 2, 3]) {
    await expect
      .poll(async () => (await traces(page, index, "lines")).length)
      .toBe(1);
    const [line] = await traces(page, index, "lines");
    expect(line?.x.length).toBeGreaterThan(2);
    expect(line?.y).toHaveLength(line?.x.length ?? 0);
    expect(
      line?.y.every((value) => value !== null && Number.isFinite(value)),
    ).toBe(true);
    await expect(chart(page, index).locator("path.js-line")).toBeVisible();
  }
};

const selectTransportCharts = async (page: Page) => {
  await show(page, "Seebeck S(T)", 1);
  await show(page, "Resistivity ρ(T)", 2);
  await show(page, "Hall coefficient RH(T)", 3);
};

const shape = (page: Page, band: number, name: "Parabolic" | "Kane") =>
  page
    .getByRole("radiogroup", { name: `Band ${String(band)} dispersion` })
    .getByRole("radio", { name, exact: true });

test("either of two bands can be the Kane band, with finite curves, and three bands are parabolic only", async ({
  page,
}) => {
  const sent: { model?: string; bands?: unknown }[] = [];
  page.on("request", (request) => {
    if (request.url().endsWith("/api/calc")) {
      sent.push(request.postDataJSON() as { model?: string; bands?: unknown });
    }
  });
  await page.goto("/fit");
  await bands(page, 2);
  const label = (text: string) => page.getByText(text, { exact: true });

  await shape(page, 2, "Kane").click();
  // The label names the bands in order, so it shows which one is Kane.
  await expect(label("SPB + SKB")).toBeVisible();
  await expect(shape(page, 2, "Kane")).toBeChecked();
  await expect(shape(page, 1, "Parabolic")).toBeChecked();
  await page.getByRole("radio", { name: "S + ρ + RH", exact: true }).click();
  // Kane takes acoustic phonons only, and E_K is a parameter.
  await expect(
    page.getByRole("combobox", { name: "Scattering" }),
  ).toContainText("Acoustic phonons");
  await expect(
    page.getByRole("textbox", { name: "EK", exact: true }),
  ).toBeVisible();
  await selectTransportCharts(page);
  await expectCurves(page);
  await expect
    .poll(() => sent.at(-1)?.bands)
    .toEqual([
      { type: "vb", valleys: 1, shape: "parabolic" },
      { type: "cb", valleys: 1, shape: "kane" },
    ]);

  // One Kane band at most: choosing band 1 moves it, and the types are free.
  await shape(page, 1, "Kane").click();
  await expect(shape(page, 1, "Kane")).toBeChecked();
  await expect(shape(page, 2, "Parabolic")).toBeChecked();
  await expect(label("SKB + SPB")).toBeVisible();
  await page
    .getByRole("radiogroup", { name: "Band 2 type" })
    .getByRole("radio", { name: "VB", exact: true })
    .click();
  await expect
    .poll(() => sent.at(-1)?.bands)
    .toEqual([
      { type: "vb", valleys: 1, shape: "kane" },
      { type: "vb", valleys: 1, shape: "parabolic" },
    ]);
  await expectCurves(page);

  // Two CB bands: E_F moves into band 1, so the curves stay.
  for (const band of ["Band 1 type", "Band 2 type"]) {
    await page
      .getByRole("radiogroup", { name: band })
      .getByRole("radio", { name: "CB", exact: true })
      .click();
  }
  await expectCurves(page);
  await expect(page.getByRole("alert")).toHaveCount(0);

  // Three bands are parabolic only: Kane is there on each card, and cannot be chosen.
  await bands(page, 3);
  await expect(label("TPB")).toBeVisible();
  for (const band of [1, 2, 3]) {
    await expect(shape(page, band, "Kane")).toBeDisabled();
  }
  await bands(page, 2);
  await expect(label("DPB")).toBeVisible();

  // Band 1 alone keeps its shape.
  await shape(page, 1, "Kane").click();
  await expect(label("SKB + SPB")).toBeVisible();
  await bands(page, 1);
  await expect(label("SKB")).toBeVisible();
  await expect(shape(page, 1, "Kane")).toBeChecked();
  await expect(page.getByRole("alert")).toHaveCount(0);
});
