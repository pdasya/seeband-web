// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import type { Selection } from "@entities/fit-model";
import type { FitState, Uncertainty } from "@entities/session";
import { done, ENGINE, RESULT } from "@entities/session/lib/engine-e7.fixture";

import { ResultParameters } from "./result-parameters";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

type Props = Parameters<typeof ResultParameters>[0];

const NET_DOPING = "constant n − p";

const row = (
  name: string,
  symbol: string,
  amount: number | null,
  more: Partial<Props["rows"][number]> = {},
): Props["rows"][number] => ({
  name,
  symbol,
  meaning: "What it means",
  value: "1",
  amount,
  unit: "",
  bounds: "",
  atBound: false,
  status: { kind: "found", status: "not_determined" },
  ...more,
});

const ROWS: Props["rows"] = [
  row("m1", "m₁", 1, {
    unit: "m_e",
    value: "1 mₑ",
    status: { kind: "fixed" },
  }),
  row("mass_ratio", "m₂/m₁", 1.8),
  row("band_offset_k", "Δ", 0.3, { unit: "eV" }),
  row("mu_300_k", "μ", 0.16628, { unit: "eV" }),
];

const range = (low: number, high: number) =>
  ({
    kind: "range",
    low,
    high,
    lowOpen: false,
    highOpen: false,
    source: "seebeck",
  }) as const;

const SPREAD: Props["spread"] = new Map<string, Uncertainty>([
  ["band_offset_k", range(0.25, 0.35)],
  ["mass_ratio", range(1.52, 2.23)],
  ["mu_300_k", { kind: "error", error: 0.0262 }],
]);

/** `slope`: dΔ/dT the fit ran with, in eV/K; left out, its result does not say. */
const show = ({
  selection = {},
  spread = SPREAD,
  slope,
  rows = ROWS,
  engine = {},
}: {
  selection?: Partial<Selection>;
  spread?: Props["spread"];
  slope?: number;
  rows?: Props["rows"];
  engine?: object;
} = {}) =>
  render(
    <ResultParameters
      engine={{ ...ENGINE, ...engine } as unknown as Props["engine"]}
      rows={rows}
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

const table = () => screen.getByRole("table", { name: "Fit parameters" });

/** Value, uncertainty and unit of a row. */
const cellsOf = (symbol: string) =>
  within(within(table()).getByText(symbol).closest("tr") as HTMLElement)
    .getAllByRole("cell")
    .slice(1, 4)
    .map((cell) => cell.textContent.replaceAll("\u00a0", " "));

const assumed = () =>
  within(screen.getByText("Assumed, not fitted").closest("dl") as HTMLElement)
    .getAllByRole("definition")
    .map((item) => item.textContent);

test("puts the gap first, and what was not fitted under the table", () => {
  show({ slope: 0 });
  const symbols = within(table())
    .getAllByRole("row")
    .slice(1)
    .map((line) => line.querySelector("td span")?.firstChild?.textContent);
  expect(symbols).toEqual(["Δ", "m₂/m₁", "μ"]);
  expect(assumed()).toEqual(["dΔ/dT = 0", NET_DOPING, "m₁ = 1 mₑ"]);
});

test("gives every value its uncertainty and unit in columns of their own", () => {
  show();
  expect(cellsOf("Δ")).toEqual(["0,30", "± 0,05", "eV"]);
  expect(cellsOf("m₂/m₁")).toEqual(["1,8", "+ 0,4− 0,3", ""]);
  expect(cellsOf("μ")).toEqual(["0,17", "± 0,03", "eV"]);
});

test("says in a line what the uncertainties are", () => {
  show();
  const line = screen.getByText(
    /For the rest: one standard error\. μ: the local error only/,
  );
  // `R_H` may be a subscript, in elements of its own.
  expect(line.closest("p")?.textContent).toMatch(
    /^For Δ and m₂\/m₁: how far each can move from here while S .*still described\. For the rest/,
  );
});

test("has no such line without an uncertainty", () => {
  show({ spread: new Map() });
  expect(screen.queryByText(/standard error\.$/)).toBeNull();
  expect(cellsOf("μ")).toEqual(["0,1663", "", "eV"]);
});

test("keeps the digits of a value the user held", () => {
  show({
    spread: new Map(),
    rows: [
      row("mu_300_k", "μ", 0.123456, {
        value: "0,12346 eV",
        unit: "eV",
        status: { kind: "held" },
      }),
    ],
  });
  expect(cellsOf("μ")).toEqual(["0,12346", "", "eV"]);
});

test.each([
  ["vb_cb", "Band gap at 300\u00a0K"],
  [undefined, "Band gap at 300\u00a0K"],
  ["vb_vb", "Band offset at 300\u00a0K"],
  ["cb_cb", "Band offset at 300\u00a0K"],
] as const)("names Δ of %s", (bandConfiguration, name) => {
  show({ selection: bandConfiguration ? { bandConfiguration } : {} });
  expect(screen.getByRole("button", { name })).toBeDefined();
});

test.each(["vb_vb", "cb_cb"] as const)(
  "assumes no constant n − p for %s",
  (bandConfiguration) => {
    show({ selection: { bandConfiguration }, slope: 0 });
    expect(assumed()).toEqual(["dΔ/dT = 0", "m₁ = 1 mₑ"]);
  },
);

test.each([
  [3e-4, "dΔ/dT = 3 × 10⁻⁴ eV/K"],
  [-3e-4, "dΔ/dT = -3 × 10⁻⁴ eV/K"],
])("names the slope the fit ran with, %s eV/K", (slope, text) => {
  show({ selection: { bandOffsetSlopeEvPerK: 1e-4 }, slope });
  expect(assumed()[0]).toBe(text);
  expect(screen.queryByText(/= 1 ×/)).toBeNull();
});

test("claims no slope where the result does not say it", () => {
  show();
  expect(assumed()).toEqual([NET_DOPING, "m₁ = 1 mₑ"]);
});

test.each(["spb", "skb", "kpb", "tpb"])("assumes neither for %s", (model) => {
  show({ selection: { model }, slope: 0 });
  expect(assumed()).toEqual(["m₁ = 1 mₑ"]);
});

test("names the bands the standard errors hold fixed", () => {
  show({
    engine: { conditional_on: ["band_offset_k", "mass_ratio", "mu_300_k"] },
  });
  expect(
    screen.getByText(/standard error, with Δ and m₂\/m₁ held fixed\./),
  ).toBeDefined();
});

test.each([
  [
    "seebeckAlone",
    "how far each can move from here while S alone is still described.",
  ],
  [
    "fit",
    "how far each can move from here while the curves are still described as well.",
  ],
  ["solutions", "how far the solutions found differ."],
] as const)("says what a range from %s is", (source, meaning) => {
  show({
    spread: new Map<string, Uncertainty>([
      ["band_offset_k", { ...range(0.25, 0.35), source }],
    ]),
  });
  expect(screen.getByText(`For Δ: ${meaning}`)).toBeDefined();
});

test("gives the meaning and the bounds on a tap", async () => {
  // jsdom has none, and the tooltip measures itself with it.
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe = vi.fn();
      unobserve = vi.fn();
      disconnect = vi.fn();
    },
  );
  show({ rows: [row("mu_300_k", "μ", 0.1, { bounds: "-2 … 2" })] });
  fireEvent.click(screen.getByRole("button", { name: /^Chemical potential/ }));
  expect((await screen.findByRole("tooltip")).textContent).toBe(
    "What it means. Bounds: -2 … 2",
  );
});
