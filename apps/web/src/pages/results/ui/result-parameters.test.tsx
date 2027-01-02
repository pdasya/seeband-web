// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, test } from "vitest";

import type { Selection } from "@entities/fit-model";
import type { FitState } from "@entities/session";
import { done, ENGINE, RESULT } from "@entities/session/lib/engine-e7.fixture";

import { ResultParameters } from "./result-parameters";

afterEach(cleanup);

type Props = Parameters<typeof ResultParameters>[0];

const NOTE = "for constant n − p";

const row = (name: string, symbol: string): Props["rows"][number] =>
  ({
    name,
    symbol,
    meaning: "",
    value: "1",
    bounds: "",
    status: { kind: "found", status: "not_determined" },
  }) as unknown as Props["rows"][number];

const RANGES: Props["spread"] = new Map([
  ["band_offset_k", { text: "0,24 … 0,25 eV", varies: false, isRange: true }],
  ["mass_ratio", { text: "1,6 … 1,9", varies: false, isRange: true }],
]);

/** `slope`: dΔ/dT the fit ran with, in eV/K; left out, its result does not say. */
const show = (
  selection: Partial<Selection>,
  spread: Props["spread"] = RANGES,
  slope?: number,
) =>
  render(
    <ResultParameters
      engine={ENGINE as unknown as Props["engine"]}
      rows={[
        row("mass_ratio", "m₂/m₁"),
        row("band_offset_k", "Δ"),
        row("mu_300_k", "μ"),
      ]}
      spread={spread}
      selection={
        { model: "dpb", scattering: "acPh", ...selection } as Selection
      }
      fit={
        {
          ...done,
          result: {
            ...RESULT,
            accepted: { bounds: {}, band_offset_slope_ev_per_k: slope },
          },
        } as FitState
      }
    />,
  );

/** The text under the value of the uncertainty column. */
const uncertaintyOf = (symbol: string) =>
  within(screen.getByText(symbol).closest("tr") as HTMLElement).getAllByRole(
    "cell",
  )[3]?.textContent;

test("says under the range of Δ, and only there, that it assumes a constant n − p", () => {
  show({ bandConfiguration: "vb_cb" });
  const [noted, ...others] = screen.getAllByText(NOTE);
  const cells = within(noted?.closest("tr") as HTMLElement).getAllByRole(
    "cell",
  );
  expect(others).toHaveLength(0);
  expect(cells[0]?.textContent).toBe("Δ");
});

test("takes a missing band configuration as VB + CB, as a fit does", () => {
  show({});
  expect(screen.getAllByText(NOTE)).toHaveLength(1);
});

test.each(["vb_vb", "cb_cb"] as const)("says nothing for %s", (bands) => {
  show({ bandConfiguration: bands });
  expect(screen.queryByText(NOTE)).toBeNull();
});

test("says nothing where Δ has no range", () => {
  show({ bandConfiguration: "vb_cb" }, new Map());
  expect(screen.queryByText(NOTE)).toBeNull();
});

describe("the slope of Δ the ranges hold for", () => {
  test.each([
    [0, "dΔ/dT = 0"],
    [3e-4, "dΔ/dT = 3 × 10⁻⁴ eV/K"],
    [-3e-4, "dΔ/dT = -3 × 10⁻⁴ eV/K"],
  ])("names %s eV/K under Δ and m₂/m₁", (slope, text) => {
    show({ bandConfiguration: "vb_cb" }, RANGES, slope);
    expect(uncertaintyOf("Δ")).toBe(
      `0,24 … 0,25 eVfor constant n − p and ${text}`,
    );
    expect(uncertaintyOf("m₂/m₁")).toBe(`1,6 … 1,9for ${text}`);
    expect(uncertaintyOf("μ")).toBe("—");
  });

  test.each(["vb_vb", "cb_cb"] as const)("stands alone for %s", (bands) => {
    show({ bandConfiguration: bands }, RANGES, 0);
    expect(uncertaintyOf("Δ")).toBe("0,24 … 0,25 eVfor dΔ/dT = 0");
  });

  test("is the fit's, not the one entered", () => {
    show({ bandOffsetSlopeEvPerK: -2e-4 }, RANGES, 3e-4);
    expect(screen.getAllByText(/dΔ\/dT = 3 /)).toHaveLength(2);
    expect(screen.queryByText(/-2/)).toBeNull();
  });

  test("is left out where the result does not say it, whatever is entered", () => {
    show({ bandOffsetSlopeEvPerK: 2e-4 });
    expect(screen.queryByText(/dΔ\/dT/)).toBeNull();
    expect(screen.getAllByText(NOTE)).toHaveLength(1);
  });

  test("is left out beside a standard error", () => {
    show(
      { bandConfiguration: "vb_vb" },
      new Map([
        ["band_offset_k", { text: "± 0,01 eV", varies: false, isRange: false }],
        ["mass_ratio", { text: "1,6 to 1,9", varies: true, isRange: true }],
      ]),
      0,
    );
    expect(uncertaintyOf("Δ")).toBe("± 0,01 eV");
    expect(uncertaintyOf("m₂/m₁")).toContain("for dΔ/dT = 0");
  });

  test.each(["spb", "skb", "kpb", "tpb"])("is left out for %s", (model) => {
    show({ model }, RANGES, 0);
    expect(screen.queryByText(/dΔ\/dT/)).toBeNull();
  });
});
