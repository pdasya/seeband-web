import type { Config, Data, Layout, Shape } from "plotly.js";

import { plotlySubscripts } from "../../lib/subscripts";

export type CurveColor = "blue" | "orange" | "teal" | "purple";

/** Values come from the server, and null marks one that is not finite, which leaves a gap. */
export interface ChartCurve {
  id: string;
  label: string;
  /** The values along the x axis, which is temperature on all but one chart. */
  temperatureK: readonly number[];
  values: readonly (number | null)[];
  color?: CurveColor;
  dashed?: boolean;
  dotted?: boolean;
}

export interface ChartMeasurements {
  label: string;
  temperatureK: readonly number[];
  values: readonly (number | null)[];
}

export interface ChartFitRange {
  minK: number;
  maxK: number;
}

export interface ReferenceLine {
  /** The line's height, or for a curve its value at the last point, where the label goes. */
  value: number;
  label: string;
  labelBelow?: boolean;
  labelAtStart?: boolean;
  inLegend?: boolean;
  curve?: {
    temperatureK: readonly number[];
    values: readonly (number | null)[];
  };
}

export interface FigureInput {
  curves: readonly ChartCurve[];
  measurements: ChartMeasurements | null;
  /** Calculated from the measurements, so that they do not pass for measured points. */
  interpolated?: ChartMeasurements | null;
  fitRange: ChartFitRange | null;
  referenceLines: readonly ReferenceLine[];
  xAxisTitle: string;
  xAxisScale?: boolean | undefined;
  yAxisTitle: string;
  /** A logarithmic y axis: values that are not positive leave a gap. */
  yAxisLog?: boolean | undefined;
  xAxisSpan?: readonly [number, number] | null | undefined;
  xAxisLog?: boolean | undefined;
  outsideRangeLabel?: string | undefined;
  yLimit?: YLimit | null | undefined;
  /** The curves are of earlier values, so they show pale until those of the current ones come. */
  outdated?: boolean | undefined;
}

export interface YLimit {
  min: number;
  max: number;
}

/** Colours and fonts from the tokens, as Plotly draws with values rather than CSS variables. */
export interface ChartTheme {
  background: string;
  grid: string;
  axis: string;
  tickText: string;
  titleText: string;
  outsideRange: string;
  measurement: string;
  measurementOutside: string;
  curves: Record<CurveColor, string>;
  fontFamily: string;
}

const CURVE_COLORS: readonly CurveColor[] = ["blue", "orange", "teal"];
const AXIS_STEP_K = 100;
const DEFAULT_MAX_K = 800;
// Past this, ticks each 100 K would crowd together, so Plotly chooses them.
const MAX_TICKED_K = 1200;
export const CHART_HEIGHT_PX = 340;

const readChartTheme = (root: Element): ChartTheme => {
  const styles = getComputedStyle(root);
  const token = (name: string) => styles.getPropertyValue(name).trim();

  return {
    // A chart sits on a card, which in the dark theme is a step above the page.
    background: token("--card"),
    grid: token("--color-zinc-200"),
    axis: token("--color-zinc-400"),
    tickText: token("--color-zinc-500"),
    titleText: token("--color-zinc-600"),
    outsideRange: token("--color-zinc-100"),
    measurement: token("--color-zinc-950"),
    measurementOutside: token("--color-zinc-400"),
    curves: {
      blue: token("--accent-blue"),
      orange: token("--accent-orange"),
      teal: token("--accent-teal"),
      purple: token("--accent-purple"),
    },
    fontFamily: token("--font-family-sans"),
  };
};

/**
 * The light theme's colours whatever the page shows, for a picture that leaves the page: a saved
 * chart or a report goes on paper or into a paper. The class comes off and back within this call,
 * so no frame is drawn without it.
 */
export const readLightChartTheme = (root: Element): ChartTheme => {
  const page = root.ownerDocument.documentElement;

  if (!page.classList.contains("dark")) {
    return readChartTheme(root);
  }
  page.classList.remove("dark");
  try {
    return readChartTheme(root);
  } finally {
    page.classList.add("dark");
  }
};

const themes = new WeakMap<Element, { dark: boolean; theme: ChartTheme }>();

/**
 * Read once per chart, as reading computed styles on every drawing forces a style pass. The tokens
 * change only with the root element's `.dark`.
 */
export const chartThemeOf = (root: Element): ChartTheme => {
  const dark = root.ownerDocument.documentElement.classList.contains("dark");
  const known = themes.get(root);

  if (known?.dark === dark) {
    return known.theme;
  }
  const theme = readChartTheme(root);
  themes.set(root, { dark, theme });

  return theme;
};

export const curveColor = (curve: ChartCurve, index: number): CurveColor =>
  curve.color ?? CURVE_COLORS[index % CURVE_COLORS.length] ?? "blue";

const axisMaxK = (input: FigureInput): number => {
  let maxK = 0;
  const include = (temperatures: readonly number[]) => {
    // A loop, as spreading a very long array into `Math.max` overflows the stack.
    for (const temperatureK of temperatures) {
      if (Number.isFinite(temperatureK) && temperatureK > maxK) {
        maxK = temperatureK;
      }
    }
  };
  for (const curve of input.curves) {
    include(curve.temperatureK);
  }
  include(input.measurements?.temperatureK ?? []);
  include(input.interpolated?.temperatureK ?? []);
  include(input.fitRange === null ? [] : [input.fitRange.maxK]);

  return maxK > 0 ? Math.ceil(maxK / AXIS_STEP_K) * AXIS_STEP_K : DEFAULT_MAX_K;
};

const Y_INTERVALS = 6;

const niceStep = (span: number): number => {
  const rough = span / Y_INTERVALS;
  const magnitude = 10 ** Math.floor(Math.log10(rough));
  const multiple = [1, 2, 5].find((value) => value * magnitude >= rough) ?? 10;

  return multiple * magnitude;
};

interface Extent {
  low: number;
  high: number;
}

const EMPTY_EXTENT: Extent = {
  low: Number.POSITIVE_INFINITY,
  high: Number.NEGATIVE_INFINITY,
};

const widened = (
  extent: Extent,
  values: readonly (number | null)[],
): Extent => {
  let { low, high } = extent;
  for (const value of values) {
    if (value !== null && Number.isFinite(value)) {
      low = Math.min(low, value);
      high = Math.max(high, value);
    }
  }

  return { low, high };
};

const modelExtent = (input: FigureInput): Extent => {
  let extent = EMPTY_EXTENT;
  for (const curve of input.curves) {
    extent = widened(extent, curve.values);
  }
  extent = widened(
    extent,
    input.referenceLines.map((line) => line.value),
  );
  for (const line of input.referenceLines) {
    extent = widened(extent, line.curve?.values ?? []);
  }

  return extent;
};

// Within the quantity's plausible span: a model far off is cut, not given the whole axis.
const limited = (
  { low, high }: Extent,
  limit: YLimit | null | undefined,
): Extent =>
  limit != null && low <= high
    ? {
        low: Math.min(Math.max(low, limit.min), limit.max),
        high: Math.max(Math.min(high, limit.max), limit.min),
      }
    : { low, high };

const yAxisTicks = (
  input: FigureInput,
): { range: [number, number]; dtick: number; tick0: number } | null => {
  // Measurements always show in full, however far they lie from the usual span.
  const { low, high } = widened(
    widened(
      limited(modelExtent(input), input.yLimit),
      input.measurements?.values ?? [],
    ),
    input.interpolated?.values ?? [],
  );

  if (low > high) {
    return null;
  }
  // One value has no span to measure, so its size sets the step.
  const span = high - low || Math.abs(high) || 1;
  const step = niceStep(span);

  return {
    range: [
      Math.floor(low / step) * step,
      (Math.floor(high / step) + 1) * step,
    ],
    dtick: step,
    tick0: 0,
  };
};

// A log axis spans at most this many decades below its largest value, so that a density that
// falls towards zero at low temperature does not squeeze the rest into the top of the chart.
const LOG_AXIS_DECADES = 7;

const logAxisRange = (input: FigureInput): { range?: [number, number] } => {
  const positive = [
    ...input.curves,
    ...(input.measurements === null ? [] : [input.measurements]),
    ...(input.interpolated == null ? [] : [input.interpolated]),
  ]
    .flatMap((series) => series.values)
    .filter(
      (value): value is number =>
        value !== null && Number.isFinite(value) && value > 0,
    );

  if (positive.length === 0) {
    return {};
  }
  const limit = input.yLimit;
  const top = limit != null && limit.max > 0 ? Math.log10(limit.max) : Infinity;
  const bottom =
    limit != null && limit.min > 0 ? Math.log10(limit.min) : -Infinity;
  const high = Math.max(
    Math.min(Math.log10(Math.max(...positive)), top),
    bottom,
  );
  const low = Math.min(
    Math.max(
      Math.log10(Math.min(...positive)),
      high - LOG_AXIS_DECADES,
      bottom,
    ),
    high,
  );
  // Plotly takes a log axis range in decades; a little room above and below the curves.
  const pad = Math.max((high - low) * 0.05, 0.1);

  return { range: [low - pad, high + pad] };
};

const outsideRangeShapes = (
  fitRange: ChartFitRange,
  maxK: number,
  theme: ChartTheme,
): Partial<Shape>[] => {
  const spans: [number, number][] = [
    [0, Math.min(fitRange.minK, maxK)],
    [Math.min(fitRange.maxK, maxK), maxK],
  ];

  return spans
    .filter(([from, to]) => to > from)
    .map(([from, to]) => ({
      type: "rect",
      layer: "below",
      xref: "x",
      yref: "paper",
      x0: from,
      x1: to,
      y0: 0,
      y1: 1,
      fillcolor: theme.outsideRange,
      line: { width: 0 },
    }));
};

// The model beyond the fit range: drawn, but plainly not what was fitted.
const OUTSIDE_LINE_WIDTH = 1.5;
const OUTSIDE_LINE_OPACITY = 0.4;
export const OUTDATED_OPACITY = 0.3;

/** A line cannot show a finite point with no finite neighbour, so that one gets a marker. */
const loneMarkerSizes = (values: readonly (number | null)[]): number[] => {
  const finite = (value: number | null | undefined) =>
    value !== null && value !== undefined && Number.isFinite(value);

  return values.map((value, point) =>
    finite(value) && !finite(values[point - 1]) && !finite(values[point + 1])
      ? 6
      : 0,
  );
};

/** The part beyond the fit range keeps the nearest point inside, so that the two parts meet. */
const splitAtFitRange = (
  curve: ChartCurve,
  fitRange: ChartFitRange | null,
): {
  inside: (number | null)[];
  outside: (number | null)[];
  insideRange: boolean[];
} | null => {
  if (fitRange === null) {
    return null;
  }
  const inside = curve.temperatureK.map((temperatureK) =>
    isInside(temperatureK, fitRange),
  );

  if (inside.every(Boolean)) {
    return null;
  }

  return {
    insideRange: inside,
    inside: curve.values.map((value, point) =>
      inside[point] === true ? value : null,
    ),
    outside: curve.values.map((value, point) =>
      inside[point] !== true ||
      inside[point - 1] === false ||
      inside[point + 1] === false
        ? value
        : null,
    ),
  };
};

export const hasCurveBeyond = (
  curves: readonly ChartCurve[],
  fitRange: ChartFitRange | null,
): boolean =>
  fitRange !== null &&
  curves.some((curve) =>
    curve.temperatureK.some(
      (temperatureK, point) =>
        !isInside(temperatureK, fitRange) &&
        curve.values[point] !== null &&
        Number.isFinite(curve.values[point]),
    ),
  );

const isInside = (temperatureK: number, fitRange: ChartFitRange | null) =>
  fitRange === null ||
  (temperatureK >= fitRange.minK && temperatureK <= fitRange.maxK);

const firstTemperature = (
  curve: NonNullable<ReferenceLine["curve"]>,
): number => {
  const point = curve.values.findIndex(
    (value) => value !== null && Number.isFinite(value),
  );

  return curve.temperatureK[Math.max(point, 0)] ?? 0;
};

const lastTemperature = (
  curve: NonNullable<ReferenceLine["curve"]>,
): number => {
  for (let point = curve.values.length - 1; point >= 0; point -= 1) {
    const value = curve.values[point];

    if (value !== null && value !== undefined && Number.isFinite(value)) {
      return curve.temperatureK[point] ?? 0;
    }
  }

  return curve.temperatureK.at(-1) ?? 0;
};

interface TraceStyle {
  values: readonly (number | null)[];
  width: number;
  opacity: number;
  /** Points that only join the faded part to the solid one get no marker of their own. */
  joins?: readonly boolean[];
  suffix?: string | undefined;
}

const curveTrace = (
  curve: ChartCurve,
  color: string,
  { values, width, opacity, joins = [], suffix }: TraceStyle,
): Data => {
  const dash =
    curve.dotted === true ? "dot" : curve.dashed === true ? "dash" : "solid";
  const markerSizes = loneMarkerSizes(values).map((size, point) =>
    joins[point] === true ? 0 : size,
  );

  return {
    type: "scatter",
    mode: markerSizes.some((size) => size > 0) ? "lines+markers" : "lines",
    name: plotlySubscripts(
      suffix === undefined ? curve.label : `${curve.label}, ${suffix}`,
    ),
    x: [...curve.temperatureK],
    y: [...values],
    connectgaps: false,
    opacity,
    marker: { color, size: markerSizes },
    line: { color, width, dash },
  };
};

const curveTraces = (input: FigureInput, theme: ChartTheme): Data[] =>
  input.curves.flatMap((curve, index) => {
    const color = theme.curves[curveColor(curve, index)];
    const parts = splitAtFitRange(curve, input.fitRange);
    const shown = input.outdated === true ? OUTDATED_OPACITY : 1;

    if (parts === null) {
      return [
        curveTrace(curve, color, {
          values: curve.values,
          width: 2,
          opacity: shown,
        }),
      ];
    }

    return [
      curveTrace(curve, color, {
        values: parts.outside,
        width: OUTSIDE_LINE_WIDTH,
        opacity: OUTSIDE_LINE_OPACITY * shown,
        joins: parts.insideRange,
        suffix: input.outsideRangeLabel,
      }),
      curveTrace(curve, color, {
        values: parts.inside,
        width: 2,
        opacity: shown,
      }),
    ];
  });

const measurementTraces = (input: FigureInput, theme: ChartTheme): Data[] => {
  const { measurements, fitRange } = input;

  return measurements === null
    ? []
    : [
        {
          type: "scatter",
          mode: "markers",
          // A point at the end of the axis would otherwise be cut in half.
          cliponaxis: false,
          name: plotlySubscripts(measurements.label),
          x: [...measurements.temperatureK],
          y: [...measurements.values],
          marker: {
            size: 6.4,
            color: theme.background,
            line: {
              width: 1.5,
              color: measurements.temperatureK.map((temperatureK) =>
                isInside(temperatureK, fitRange)
                  ? theme.measurement
                  : theme.measurementOutside,
              ),
            },
          },
        },
      ];
};

const interpolatedTraces = (input: FigureInput, theme: ChartTheme): Data[] =>
  input.interpolated == null
    ? []
    : [
        {
          type: "scatter",
          mode: "markers",
          cliponaxis: false,
          name: plotlySubscripts(input.interpolated.label),
          x: [...input.interpolated.temperatureK],
          y: [...input.interpolated.values],
          marker: { size: 5, color: theme.curves.orange },
        },
      ];

const referenceTraces = (input: FigureInput, theme: ChartTheme): Data[] =>
  input.referenceLines.flatMap((line) =>
    line.curve === undefined
      ? []
      : [
          {
            type: "scatter",
            mode: "lines",
            name: plotlySubscripts(line.label),
            x: [...line.curve.temperatureK],
            y: [...line.curve.values],
            connectgaps: false,
            showlegend: line.inLegend === true,
            hoverinfo: "skip",
            line: { color: theme.axis, width: 1, dash: "dash" },
          } satisfies Data,
        ],
  );

const axisFonts = (theme: ChartTheme) => ({
  tickFont: { size: 11, color: theme.tickText, family: theme.fontFamily },
  titleFont: { size: 12, color: theme.titleText, family: theme.fontFamily },
});

const xAxisRange = (input: FigureInput, maxK: number): [number, number] => {
  if (input.xAxisSpan == null) {
    return [0, maxK];
  }
  const [from, to] = input.xAxisSpan;

  return input.xAxisLog === true
    ? [Math.log10(from), Math.log10(to)]
    : [from, to];
};

const xAxis = (
  input: FigureInput,
  theme: ChartTheme,
  maxK: number,
): NonNullable<Layout["xaxis"]> => {
  const { tickFont, titleFont } = axisFonts(theme);

  return {
    range: xAxisRange(input, maxK),
    ...(input.xAxisLog === true
      ? { type: "log" as const, exponentformat: "power" as const }
      : {}),
    showgrid: false,
    zeroline: false,
    showline: true,
    linecolor: theme.axis,
    title: { text: plotlySubscripts(input.xAxisTitle), font: titleFont },
    ...(input.xAxisScale === false
      ? { showticklabels: false, ticks: "" as const }
      : {
          ticks: "outside" as const,
          ticklen: 5,
          tickcolor: theme.axis,
          tickfont: tickFont,
        }),
    ...(input.xAxisSpan == null && maxK <= MAX_TICKED_K
      ? { dtick: AXIS_STEP_K }
      : {}),
  };
};

const yAxis = (
  input: FigureInput,
  theme: ChartTheme,
): NonNullable<Layout["yaxis"]> => {
  const { tickFont, titleFont } = axisFonts(theme);

  return {
    // An SI letter such as µ would read as part of the unit in the axis title.
    exponentformat: "e",
    title: { text: plotlySubscripts(input.yAxisTitle), font: titleFont },
    gridcolor: theme.grid,
    zeroline: false,
    tickfont: tickFont,
    automargin: true,
    ...(input.yAxisLog === true
      ? {
          type: "log" as const,
          exponentformat: "power" as const,
          ...logAxisRange(input),
        }
      : yAxisTicks(input)),
  };
};

const figureShapes = (
  input: FigureInput,
  theme: ChartTheme,
  maxK: number,
): Partial<Shape>[] => [
  ...(input.fitRange === null
    ? []
    : outsideRangeShapes(input.fitRange, maxK, theme)),
  ...input.referenceLines
    .filter((line) => line.curve === undefined)
    .map((line): Partial<Shape> => ({
      type: "line",
      layer: "above",
      xref: "paper",
      yref: "y",
      x0: 0,
      x1: 1,
      y0: line.value,
      y1: line.value,
      line: { color: theme.axis, width: 1, dash: "dash" },
    })),
];

const annotationX = (input: FigureInput, line: ReferenceLine) => {
  if (line.curve === undefined) {
    return { xref: "paper" as const, x: 1 };
  }
  const at =
    line.labelAtStart === true
      ? firstTemperature(line.curve)
      : lastTemperature(line.curve);

  return {
    xref: "x" as const,
    x: input.xAxisLog === true ? Math.log10(at) : at,
  };
};

const figureAnnotations = (
  input: FigureInput,
  theme: ChartTheme,
): NonNullable<Layout["annotations"]> =>
  input.referenceLines
    .filter((line) => !(line.curve !== undefined && line.inLegend === true))
    .map((line) => ({
      ...annotationX(input, line),
      yref: "y",
      y:
        input.yAxisLog === true && line.value > 0
          ? Math.log10(line.value)
          : line.value,
      xanchor: line.labelAtStart === true ? "left" : "right",
      yanchor: line.labelBelow === true ? "top" : "bottom",
      showarrow: false,
      text: plotlySubscripts(line.label),
      font: { size: 11, color: theme.titleText, family: theme.fontFamily },
    }));

const figureLayout = (
  input: FigureInput,
  theme: ChartTheme,
  maxK: number,
): Partial<Layout> => ({
  height: CHART_HEIGHT_PX,
  autosize: true,
  margin: { t: 16, r: 16, b: 52, l: 56 },
  paper_bgcolor: theme.background,
  plot_bgcolor: theme.background,
  font: { family: theme.fontFamily },
  // The decimal comma of the rest of the app, with no grouping.
  separators: ",",
  showlegend: false,
  hovermode: "closest",
  xaxis: xAxis(input, theme, maxK),
  yaxis: yAxis(input, theme),
  shapes: figureShapes(input, theme, maxK),
  annotations: figureAnnotations(input, theme),
});

/** It calculates nothing about the physics. */
export const buildFigure = (
  input: FigureInput,
  theme: ChartTheme,
): { data: Data[]; layout: Partial<Layout> } => {
  const maxK = axisMaxK(input);
  const references = referenceTraces(input, theme);
  // Model lines last, so that the hollow markers, filled with the background, do not cut them.
  // A reference named in the legend goes over the points too, so that points on it do not
  // hide it.
  const named = (trace: Data) => "showlegend" in trace && trace.showlegend;

  return {
    data: [
      ...references.filter((trace) => !named(trace)),
      ...interpolatedTraces(input, theme),
      ...measurementTraces(input, theme),
      ...references.filter(named),
      ...curveTraces(input, theme),
    ],
    layout: figureLayout(input, theme, maxK),
  };
};

export const PLOT_CONFIG: Partial<Config> = {
  displayModeBar: false,
  responsive: true,
  scrollZoom: false,
};
