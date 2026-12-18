import type { ChartTabView } from "@/model/chartTabs";
import { plainSubscripts } from "@/lib/subscripts";
import { commented, csvField, numberText } from "@/model/exportFiles";
import { STRINGS } from "@/strings";

const { chart: text } = STRINGS;

/**
 * The numbers a chart draws as one CSV, a row for each point of each series: the curves, the
 * gray comparison curves and the measured points, with the axis titles (and their units) as the
 * column names, after a comment line that says what the chart is. Long format, so that series on
 * different x grids need no blank cells.
 */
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
  // What the chart is, with its temperature for Pisarenko and Jonker, as a comment line, after
  // the header of the session, model and values it is drawn from.
  return (
    commented([...sessionHeader, plainSubscripts(view.description)]) +
    [header, ...rows].join("\n") +
    "\n"
  );
}

/** Whether a chart draws any number, so that its CSV is not a header alone. */
export function hasNumbers(view: ChartTabView): boolean {
  return [
    ...view.curves,
    ...(view.measurements ? [view.measurements] : []),
  ].some(({ values }) =>
    values.some((value) => value !== null && Number.isFinite(value)),
  );
}
