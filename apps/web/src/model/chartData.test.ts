import { expect, test } from "vitest";

import { chartCsv, hasNumbers } from "@/model/chartData";
import type { ChartTabView } from "@/model/chartTabs";

const VIEW = {
  empty: null,
  curves: [
    {
      id: "jonker_seebeck_v_per_k",
      label: "Model",
      temperatureK: [1e4, 1e5],
      values: [200, null],
    },
  ],
  measurements: { label: "Data at 300 K", temperatureK: [3e4], values: [150] },
  interpolated: null,
  referenceLines: [
    {
      value: 210,
      label: "SPB",
      inLegend: true,
      curve: { temperatureK: [1e4], values: [210] },
    },
  ],
  yAxisTitle: "S, µV/K",
  description: "Chart of S against σ at 300 K",
  note: null,
} as unknown as ChartTabView;

test("a chart's CSV has the session header, then what it draws", () => {
  const lines = chartCsv(VIEW, "σ, S/m", ["SeeBand 1.0", "Model: DPB"]).split(
    "\n",
  );
  expect(lines.slice(0, 3)).toEqual([
    "# SeeBand 1.0",
    "# Model: DPB",
    "# Chart of S against σ at 300 K",
  ]);
  expect(lines).toContain("Model,10000,200");
  expect(lines).toContain("SPB,10000,210");
  expect(lines.some((line) => line.startsWith("Data at 300 K,30000"))).toBe(
    true,
  );
  // A gap is left out, not written as an empty value.
  expect(lines.filter((line) => line.startsWith("Model,"))).toHaveLength(1);
});

test("a chart with only gaps has no numbers to save", () => {
  expect(hasNumbers(VIEW)).toBe(true);
  expect(
    hasNumbers({ ...VIEW, curves: [], measurements: null } as ChartTabView),
  ).toBe(false);
});
