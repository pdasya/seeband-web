// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import type { Selection } from "@entities/fit-model";
import type { FitState } from "@entities/session";
import { done, ENGINE } from "@entities/session/lib/engine-e7.fixture";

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

const show = (
  selection: Partial<Selection>,
  spread: Props["spread"] = new Map([
    ["band_offset_k", { text: "0,24 … 0,25 eV", varies: false }],
    ["mass_ratio", { text: "1,6 … 1,9", varies: false }],
  ]),
) =>
  render(
    <ResultParameters
      engine={ENGINE as unknown as Props["engine"]}
      rows={[row("mass_ratio", "m₂/m₁"), row("band_offset_k", "Δ")]}
      spread={spread}
      selection={
        { model: "dpb", scattering: "acPh", ...selection } as Selection
      }
      fit={done as FitState}
    />,
  );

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
