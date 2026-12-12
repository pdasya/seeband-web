import { bands } from "./support/bands";
import { expect, test, type Page } from "@playwright/test";

import { CALC, serveModels } from "./support/models";

async function open(page: Page) {
  await serveModels(page);
  await page.goto("/fit");
  await expect(page.getByRole("slider", { name: "EF" })).toBeVisible();
}

const field = (page: Page, name: string) =>
  page.getByRole("textbox", { name, exact: true });
const slider = (page: Page, name: string) =>
  page.getByRole("slider", { name, exact: true });
const choose = (page: Page, name: string) =>
  page.getByRole("radio", { name, exact: true }).click();

async function chooseScattering(page: Page, name: RegExp) {
  await page.getByRole("combobox", { name: "Scattering" }).click();
  await page.getByRole("option", { name }).click();
}

async function moveAway(page: Page) {
  await page.getByRole("link", { name: "Results", exact: true }).click();
  await page.getByRole("link", { name: "Model fit" }).click();
}

/** What the session holds for a mode, in core units. */
function stored(page: Page, fitMode: string) {
  return page.evaluate(async (id) => {
    const path = "/src/session/store.ts";
    const { useSessionStore } = (await import(/* @vite-ignore */ path)) as {
      useSessionStore: {
        getState: () => { parameters: Record<string, object | undefined> };
      };
    };
    return useSessionStore.getState().parameters[id];
  }, fitMode);
}

test("starts with the mode's parameters, defaults and ranges", async ({
  page,
}) => {
  await open(page);

  await expect(field(page, "m₂/m₁")).toHaveValue("1,01");
  // Energies show in eV: 1000 K and -100 K, to 0,01 eV.
  await expect(field(page, "Eg")).toHaveValue("0,09");
  await expect(field(page, "EF")).toHaveValue("-0,01");
  await expect(field(page, "A")).toHaveValue("40000");
  await expect(field(page, "B")).toHaveValue("1");
  // The legacy E_F fit bounds, ±0.3 eV (±3481.35 K), which the slider follows.
  await expect(slider(page, "EF")).toHaveAttribute(
    "aria-valuemin",
    "-0.2999995315216912",
  );
  await expect(slider(page, "EF")).toHaveAttribute(
    "aria-valuemax",
    "0.2999995315216912",
  );
  await expect(page.getByText("-0,3", { exact: true }).first()).toBeVisible();
  await expect(field(page, "EF")).toHaveAccessibleDescription(
    "Fermi energy at T = 0, in eV",
  );
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("a parameter's meaning shows on its (i), not under it", async ({
  page,
}) => {
  await open(page);
  const about = page.getByRole("button", { name: "About m₂/m₁" });
  const tip = page.getByRole("tooltip");
  await expect(tip).toHaveCount(0);

  await about.hover();
  await expect(tip).toContainText(/^single-valley mass ratio m₂\/m₁/);
  await page.getByRole("heading", { name: "Parameters" }).hover();
  await expect(tip).toHaveCount(0);

  // A keyboard reaches it too.
  await page.getByRole("button", { name: "About Eg" }).focus();
  await expect(tip).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(tip).toHaveCount(0);
});

test("parameters follow the scattering type and fit mode", async ({ page }) => {
  await open(page);

  await chooseScattering(page, /dis\)/);
  await expect(field(page, "F")).toBeVisible();
  await expect(field(page, "G")).toBeVisible();
  await expect(field(page, "A")).toHaveCount(0);

  await chooseScattering(page, /Ionized impurities/);
  for (const name of ["A", "B"]) {
    await expect(field(page, name)).toBeVisible();
  }
  await expect(field(page, "F")).toHaveCount(0);
  await expect(field(page, "m₁")).toHaveCount(0);

  await choose(page, "S + ρ + RH");
  await expect(field(page, "m₁")).toBeVisible();

  await choose(page, "S");
  await expect(slider(page, "EF")).toBeVisible();
  await expect(field(page, "A")).toHaveCount(0);
});

test("the SPB mass spans both signs, and is marked as not fitted", async ({
  page,
}) => {
  await open(page);
  await bands(page, 1);

  await expect(field(page, "m*/mₑ")).toHaveValue("1,01");
  const panel = page
    .locator("section")
    .filter({ has: page.getByRole("heading", { name: "Parameters" }) });
  await expect(panel.getByText("CB", { exact: true })).toBeVisible();
  await expect(slider(page, "m*/mₑ")).toHaveAttribute("aria-valuemin", "-3");
  await expect(slider(page, "m*/mₑ")).toHaveAttribute("aria-valuemax", "3");
  await expect(
    page
      .locator("section")
      .filter({ has: page.getByRole("heading", { name: "Parameters" }) })
      .getByText("not fitted"),
  ).toHaveCount(1);

  await field(page, "m*/mₑ").fill("-2.5");
  await field(page, "m*/mₑ").press("Enter");

  await expect(slider(page, "m*/mₑ")).toHaveAttribute("aria-valuenow", "-2.5");
  await expect(panel.getByText("VB", { exact: true })).toBeVisible();
  await expect(panel.getByText("CB", { exact: true })).toHaveCount(0);
  expect(await stored(page, "spb_s")).toMatchObject({ band_mass: -2.5 });
});

test("a typed value counts on leaving the field, and moves the slider", async ({
  page,
}) => {
  await open(page);

  await field(page, "Eg").fill("0.1234");
  await expect(slider(page, "Eg")).toHaveAttribute(
    "aria-valuenow",
    "0.0861733326215",
  );

  await field(page, "Eg").blur();

  await expect(slider(page, "Eg")).toHaveAttribute("aria-valuenow", "0.1234");
  expect(await stored(page, "dpb_s_rho")).toEqual({
    band_gap: 1431.9975362,
  });
  await moveAway(page);
  await expect(field(page, "Eg")).toHaveValue("0,12");
});

// Beyond ±1,03 eV, the fit bounds of ±12000 K as they show.
for (const typed of ["1,04", "-1,04", "", "abc", "1,2,3"]) {
  test(`"${typed}" is refused, says why, and keeps the last value`, async ({
    page,
  }) => {
    await open(page);
    await field(page, "Eg").fill("0,05");
    await field(page, "Eg").press("Enter");

    await field(page, "Eg").fill(typed);
    await field(page, "Eg").blur();

    await expect(field(page, "Eg")).toHaveAttribute("aria-invalid", "true");
    await expect(page.getByRole("alert")).toContainText(
      "Eg: enter a number from -1,03 to 1,03",
    );
    expect(await stored(page, "dpb_s_rho")).toEqual({
      band_gap: 580.225906078,
    });

    await moveAway(page);
    await expect(field(page, "Eg")).toHaveValue("0,05");
    await expect(page.getByRole("alert")).toHaveCount(0);
  });
}

test("moving the slider replaces a refused number", async ({ page }) => {
  await open(page);
  await field(page, "Eg").fill("9999");
  await field(page, "Eg").blur();
  await expect(page.getByRole("alert")).toBeVisible();

  await slider(page, "Eg").press("ArrowRight");

  await expect(page.getByRole("alert")).toHaveCount(0);
  // One step of 0,01 eV from 1000 K.
  await expect(field(page, "Eg")).toHaveValue("0,1");
});

test("numbers show a decimal comma, and take a comma or a point", async ({
  page,
}) => {
  await open(page);

  await expect(field(page, "m₂/m₁")).toHaveValue("1,01");
  // Eg's slider ends at its fit bound of 12000 K.
  await expect(page.getByText("1,03", { exact: true })).toBeVisible();

  await field(page, "Eg").fill("0,12");
  await field(page, "Eg").blur();
  await expect(slider(page, "Eg")).toHaveAttribute("aria-valuenow", "0.12");
  await expect(field(page, "Eg")).toHaveValue("0,12");

  await field(page, "Eg").fill("0.13");
  await field(page, "Eg").blur();
  await expect(slider(page, "Eg")).toHaveAttribute("aria-valuenow", "0.13");
  await expect(field(page, "Eg")).toHaveValue("0,13");
});

test("a message about a number is tied to its field", async ({ page }) => {
  await open(page);

  await field(page, "EF").fill("9999");
  await field(page, "EF").blur();

  await expect(field(page, "EF")).toHaveAccessibleDescription(
    /Fermi energy.*enter a number from -0,3 to 0,3/,
  );
});

test("ionized amplitude controls retain their values", async ({ page }) => {
  await open(page);
  await bands(page, 1);
  await choose(page, "S + ρ");
  await chooseScattering(page, /Ionized impurities/);
  await field(page, "A").fill("42000");
  await field(page, "A").press("Enter");
  await slider(page, "A").press("ArrowRight");
  expect(await stored(page, "spb_s_rho")).toMatchObject({ A: 43000 });
  await expect(field(page, "A")).toHaveValue("43000");
});

test("the keyboard moves by the description's step", async ({ page }) => {
  await open(page);

  await slider(page, "A").press("ArrowRight");
  await expect(field(page, "A")).toHaveValue("41000");
  await slider(page, "A").press("ArrowLeft");
  await slider(page, "A").press("ArrowDown");
  await expect(field(page, "A")).toHaveValue("39000");
  await slider(page, "A").press("PageUp");
  await expect(field(page, "A")).toHaveValue("49000");
  await slider(page, "A").press("Shift+ArrowLeft");
  await expect(field(page, "A")).toHaveValue("39000");
  await slider(page, "A").press("Shift+PageUp");
  await expect(field(page, "A")).toHaveValue("49000");
  await slider(page, "A").press("PageDown");
  // The ends are the fit bounds, 0.1 to 10⁷ S/m.
  await slider(page, "A").press("Home");
  await expect(field(page, "A")).toHaveValue("0,1");
  await slider(page, "A").press("End");
  await expect(field(page, "A")).toHaveValue("10000000");
});

test("a value between steps stays, and a step moves on from it", async ({
  page,
}) => {
  await open(page);
  await field(page, "m₂/m₁").fill("1.234");
  await field(page, "m₂/m₁").blur();

  await expect(slider(page, "m₂/m₁")).toHaveAttribute("aria-valuenow", "1.234");
  await slider(page, "m₂/m₁").press("ArrowRight");

  await expect(field(page, "m₂/m₁")).toHaveValue("1,244");
});

test("G with RH keeps its default off the large step", async ({ page }) => {
  await open(page);
  await choose(page, "S + ρ + RH");
  await chooseScattering(page, /dis\)/);

  await expect(field(page, "G")).toHaveValue("1");
  await expect(slider(page, "G")).toHaveAttribute("aria-valuenow", "1");
  await slider(page, "G").press("ArrowRight");
  await expect(field(page, "G")).toHaveValue("2");
});

test("dragging moves by whole control units, not by the step", async ({
  page,
}) => {
  await open(page);
  await choose(page, "S + ρ + RH");
  await chooseScattering(page, /dis\)/);
  await slider(page, "G").scrollIntoViewIfNeeded();
  const box = await slider(page, "G").locator("..").locator("..").boundingBox();
  if (box === null) {
    throw new Error("No slider");
  }

  await page.mouse.click(box.x + box.width * 0.4, box.y + box.height / 2);

  // About 4.06 over the fit bounds of 0.1 to 10. With its step of 1 as a grid, only 0.1, 1.1 and
  // so on could be reached.
  const value = Number((await field(page, "G").inputValue()).replace(",", "."));
  expect(value).not.toBe(4.1);
  expect(value).toBeGreaterThan(3.9);
  expect(value).toBeLessThan(4.09);
  expect(value * 100).toBeCloseTo(Math.round(value * 100), 6);
});

test("ionized scattering has no mixed-scattering controls", async ({
  page,
}) => {
  await open(page);
  await chooseScattering(page, /Ionized impurities/);
  await expect(field(page, "A")).toBeVisible();
  await expect(field(page, "B")).toBeVisible();
  await expect(field(page, "C")).toHaveCount(0);
  await expect(field(page, "D")).toHaveCount(0);
});

test("values follow to another fit mode and model, by parameter", async ({
  page,
}) => {
  await open(page);
  await bands(page, 1);
  await field(page, "EF").fill("0,06");
  await field(page, "EF").blur();

  // SPB S + ρ starts from m = -1 on its own, but takes the m shown in S.
  await choose(page, "S + ρ");
  await expect(field(page, "EF")).toHaveValue("0,06");
  await expect(field(page, "m*/mₑ")).toHaveValue("1,01");
  await field(page, "EF").fill("0,05");
  await field(page, "EF").blur();

  await bands(page, 2);
  await expect(field(page, "EF")).toHaveValue("0,05");
  await expect(field(page, "m₂/m₁")).toHaveValue("1,01");
  await field(page, "EF").fill("0,04");
  await field(page, "EF").blur();

  await bands(page, 1);
  await expect(field(page, "EF")).toHaveValue("0,04");
});

test("a refused number does not follow to another fit mode", async ({
  page,
}) => {
  await open(page);
  await field(page, "Eg").fill("9999");
  await field(page, "Eg").blur();
  await expect(page.getByRole("alert")).toBeVisible();

  await choose(page, "S");

  await expect(field(page, "Eg")).toHaveValue("0,09");
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("leaving a field unchanged keeps a result and the exact value", async ({
  page,
}) => {
  await open(page);
  const fitStatus = () =>
    page.evaluate(async () => {
      const path = "/src/session/store.ts";
      const { useSessionStore } = (await import(/* @vite-ignore */ path)) as {
        useSessionStore: { getState: () => { fit: { status: string } } };
      };
      return useSessionStore.getState().fit.status;
    });
  await page.evaluate(async () => {
    const path = "/src/session/store.ts";
    const { useSessionStore } = (await import(/* @vite-ignore */ path)) as {
      useSessionStore: {
        getState: () => {
          fitRequested: () => number;
          fitEvent: (run: number, event: object) => void;
          setParameter: (mode: string, name: string, value: number) => void;
        };
      };
    };
    const state = useSessionStore.getState();
    state.setParameter("dpb_s_rho", "band_gap", 1000.0000000000001);
    state.fitEvent(state.fitRequested(), {
      type: "done",
      result: {
        parameters: {},
        status: "converged",
        parameter_errors: {},
        parameter_status: {},
        at_bounds: [],
        known_issues: [],
      },
    });
  });

  await field(page, "Eg").focus();
  await field(page, "Eg").press("Enter");
  await field(page, "Eg").blur();
  // Typing the number that is shown, written differently, is no change either.
  // 1000 K shows as 0,09 eV.
  await field(page, "Eg").fill("0,090");
  await field(page, "Eg").blur();

  expect(await fitStatus()).not.toBe("idle");
  expect(await stored(page, "dpb_s_rho")).toEqual({
    band_gap: 1000.0000000000001,
  });

  await slider(page, "Eg").press("ArrowRight");
  await expect.poll(fitStatus).toBe("idle");
});

test("S alone with two bands cautions above the fields, and says when E_F is in the gap", async ({
  page,
}) => {
  await open(page);
  // After serveModels' own, so that it answers. E_F at or above 0 K is in the gap, as for a
  // positive gap. Once `holding`, answers wait for the test, to see the cue while one is due.
  let holding = false;
  let release = () => {};
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/calc", async (route) => {
    const { parameters } = route.request().postDataJSON() as {
      parameters: Record<string, number>;
    };
    const inGap = (parameters.fermi_energy ?? -1) >= 0;
    if (holding) await held;
    await route.fulfill({
      json: { ...CALC, known_issues: inGap ? ["fermi_energy_in_gap"] : [] },
    });
  });
  const caution = page.getByText(
    /^Seebeck data alone can leave several band parameters undetermined\./,
  );
  const cue = page.getByText(
    "With these band edges, every EF inside the gap gives the same S, ρ and RH, so no data set it there.",
  );
  // S + ρ has data on more than the bands.
  await expect(caution).toHaveCount(0);

  await choose(page, "S");
  await expect(caution).toBeVisible();
  await field(page, "EF").fill("0,05");
  await field(page, "EF").blur();
  await expect(cue).toBeVisible();
  // Out of the gap: the cue goes as soon as the curves are asked for, not when they arrive.
  holding = true;
  await field(page, "EF").fill("-0,01");
  await field(page, "EF").blur();
  await expect(cue).toHaveCount(0);
  release();
  await expect(cue).toHaveCount(0);
  // The caution stays while a value is held.
  await page
    .getByRole("button", { name: "Hold EF at its value in a fit" })
    .click();
  await expect(caution).toBeVisible();

  await choose(page, "S + ρ");
  await expect(caution).toHaveCount(0);
});

test("a failed request for the curves ends the in-gap cue", async ({
  page,
}) => {
  await open(page);
  let fail = false;
  await page.route("**/api/calc", (route) =>
    fail
      ? route.fulfill({
          status: 500,
          json: { code: "internal", message: "x", details: [] },
        })
      : route.fulfill({
          json: { ...CALC, known_issues: ["fermi_energy_in_gap"] },
        }),
  );
  const cue = page.getByText(/every EF inside the gap/);
  await choose(page, "S");
  await field(page, "EF").fill("0,05");
  await field(page, "EF").blur();
  await expect(cue).toBeVisible();
  fail = true;
  await field(page, "EF").fill("0,06");
  await field(page, "EF").blur();
  await expect(cue).toHaveCount(0);
});

test.describe("on a touch screen", () => {
  test.use({ hasTouch: true });

  test("a tap on (i) shows the meaning, and a tap beside it hides it", async ({
    page,
  }) => {
    // Safari on iOS does not focus a button that is tapped, so focus cannot open it there.
    await page.addInitScript(() => {
      document.addEventListener(
        "mousedown",
        (event) => {
          event.preventDefault();
        },
        true,
      );
    });
    await open(page);
    const tip = page.getByRole("tooltip");

    await page.getByRole("button", { name: "About Eg" }).tap();
    await expect(
      page.getByRole("button", { name: "About Eg" }),
    ).not.toBeFocused();
    await expect(tip).toContainText("in eV");

    await page.getByRole("heading", { name: "Parameters" }).tap();
    await expect(tip).toHaveCount(0);
  });
});

test("a change of model says what it took along, and that E_F counts from another edge", async ({
  page,
}) => {
  await open(page);
  await bands(page, 1);

  await expect(
    page.getByRole("status").filter({ hasText: "taken from DPB" }),
  ).toHaveText(
    "EF taken from DPB, with any bounds and holds. EF counts from the band edge in SPB and SKB and from the top of band 1 in DPB, so check it.",
  );
  await choose(page, "S + ρ");
  await expect(page.getByText(/taken from DPB/)).toHaveCount(0);
});
