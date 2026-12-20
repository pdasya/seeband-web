import { plainSubscripts } from "@shared/lib/subscripts";

import { SESSION_STRINGS } from "../config/strings";
import type { ChartTabView } from "./chart-tabs";
import { commented, csvField, numberText } from "./export-files";

const { chart: text } = SESSION_STRINGS;

/** Long format, so that series on different x grids need no blank cells. */
export function chartCsv(
  view: ChartTabView,
  xAxisTitle: string,
  sessionHeader: readonly string[] = [],
): string {
  const series = [
    ...view.curves.map(({ label, temperatureK, values }) => ({
      label,
      x: temperatureK,
      y: values,
    })),
    ...view.referenceLines.flatMap(({ label, curve }) =>
      curve === undefined
        ? []
        : [{ label, x: curve.temperatureK, y: curve.values }],
    ),
    ...[view.measurements, view.interpolated].flatMap((points) =>
      points === null
        ? []
        : [{ label: points.label, x: points.temperatureK, y: points.values }],
    ),
  ];
  const rows = series.flatMap(({ label, x, y }) =>
    x.flatMap((at, index) => {
      const value = y[index] ?? null;

      return value === null || !Number.isFinite(value)
        ? []
        : [
            [
              csvField(plainSubscripts(label)),
              numberText(at),
              numberText(value),
            ].join(","),
          ];
    }),
  );
  const header = [text.dataSeries, xAxisTitle, view.yAxisTitle]
    .map((title) => csvField(plainSubscripts(title)))
    .join(",");

  return (
    commented([...sessionHeader, plainSubscripts(view.description)]) +
    [header, ...rows].join("\n") +
    "\n"
  );
}

export function hasNumbers(view: ChartTabView): boolean {
  return [
    ...view.curves,
    ...(view.measurements ? [view.measurements] : []),
  ].some(({ values }) =>
    values.some((value) => value !== null && Number.isFinite(value)),
  );
}
