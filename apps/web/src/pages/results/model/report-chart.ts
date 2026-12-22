import {
  bandGapForTab,
  CHART_ONLY_KINDS,
  type ChartTab,
  chartTabView,
  DERIVED_KINDS_ASKED,
  type DerivedKind,
  derivedKind,
  isQuantityTab,
  type LiveCalc,
  SESSION_STRINGS,
  type SessionState,
} from "@entities/session";
import type { Schema } from "@shared/api";
import { chartImage, hasCurveBeyond } from "@shared/ui/transport-chart";
import { beyondFitRange } from "@widgets/chart-grid";

import { RESULTS_STRINGS } from "../config/strings";

const { report: text } = RESULTS_STRINGS;
const { chart: chartText } = SESSION_STRINGS;

export const ADDITIONAL: readonly ChartTab[] = [
  "chemical_potential",
  "bands",
  "carrier_concentration",
  "lorenz_number",
  "thermal_conductivity",
  "bipolar_thermal_conductivity",
];

export interface ReportChart {
  tab: ChartTab;
  title: string;
  src: string | null;
  /** What each line and set of points is, as a picture has no legend of its own. */
  legend: string;
  note: string | null;
  /** Why the chart is not drawn, as the screen says it, so that paper shows it was not left out. */
  missing: string | null;
}

type Mode = Schema<"FitModeResponse">;
type View = ReturnType<typeof chartTabView>;
type FitRange = { minK: number; maxK: number } | null;
type Energy = Parameters<typeof chartTabView>[2]["energy"];

/** A picture ready to paint, so that print does not take the page before it is. */
const decoded = async (src: string): Promise<string> => {
  const picture = new Image();
  picture.src = src;
  await picture.decode();

  return src;
};

const rangeOf = (minK: number | null, maxK: number | null): FitRange =>
  minK === null || maxK === null ? null : { minK, maxK };

interface ChartOptions {
  tab: ChartTab;
  mode: Mode;
  energy: Energy;
  measured: LiveCalc;
  derived: Record<DerivedKind, LiveCalc>;
  /** The session as it was when the report was asked for, the same for every chart. */
  session: Pick<
    SessionState,
    "data" | "interpolation" | "parameters" | "selection"
  >;
}

const reportView = ({
  tab,
  mode,
  energy,
  measured,
  derived,
  session,
}: ChartOptions): View => {
  const { data, interpolation, parameters, selection } = session;
  const kind = derivedKind(tab, mode);

  return chartTabView(
    tab,
    mode,
    {
      data,
      interpolation,
      bandGapK: bandGapForTab(tab, mode, parameters, selection),
      energy,
      fitRange: rangeOf(selection.minTemperatureK, selection.maxTemperatureK),
    },
    isQuantityTab(tab) || tab === "bands" || tab === "conductivity"
      ? measured.result
      : null,
    kind === null ? null : derived[kind].result,
  );
};

// Paper has no hover, so the caption says what the faded line is.
const chartLegend = (view: View, fitRange: FitRange): string => {
  const beyond = hasCurveBeyond(view.curves, fitRange)
    ? beyondFitRange(fitRange)
    : undefined;

  return [
    text.legend([
      ...(view.measurements === null ? [] : [view.measurements.label]),
      ...(view.interpolated === null || view.interpolated === undefined
        ? []
        : [view.interpolated.label]),
      ...view.curves.map(({ label }) => label),
    ]),
    ...(beyond === undefined ? [] : [beyond.description]),
  ].join(" ");
};

const drawnChart = async (view: View, fitRange: FitRange): Promise<string> =>
  decoded(
    await chartImage({
      curves: view.curves,
      measurements: view.measurements,
      interpolated: view.interpolated,
      fitRange,
      referenceLines: view.referenceLines,
      xAxisTitle: chartText.temperatureAxis,
      yAxisTitle: view.yAxisTitle,
      yAxisLog: view.yAxisLog,
    }),
  );

/** One chart of the report, drawn as a picture, or the reason it is not. */
export const reportChart = async (
  options: ChartOptions,
): Promise<ReportChart> => {
  const { tab, session } = options;
  const view = reportView(options);
  const title = chartText.tabs[tab];

  if (view.empty !== null) {
    return {
      tab,
      title,
      src: null,
      legend: "",
      note: null,
      missing: text.notDrawn(view.empty.title, view.empty.text),
    };
  }
  const { minTemperatureK: minK, maxTemperatureK: maxK } = session.selection;
  // Every chart of temperature, as its model curve runs beyond the fit range.
  const fitRange = view.xAxis === undefined ? rangeOf(minK, maxK) : null;
  const src = await drawnChart(view, fitRange);

  return {
    tab,
    title,
    src,
    legend: chartLegend(view, fitRange),
    note: view.note,
    missing: null,
  };
};

export const curveCoreVersions = (
  measured: LiveCalc,
  derived: Record<DerivedKind, LiveCalc>,
): (string | undefined)[] =>
  [measured.result, ...Object.values(derived).map(({ result }) => result)]
    .filter((result) => result !== null)
    .map((result) => result.core_version);

// Every curve the mode offers is in, as a chart left out for want of one would go unnoticed.
export const reportReady = ({
  mode,
  measured,
  derived,
}: {
  mode: Mode | undefined;
  measured: LiveCalc;
  derived: Record<DerivedKind, LiveCalc>;
}): boolean =>
  mode !== undefined &&
  measured.result !== null &&
  measured.stale !== true &&
  DERIVED_KINDS_ASKED.every(
    (kind) =>
      // Results does not draw these, so the report waits for none of them.
      CHART_ONLY_KINDS.includes(kind) ||
      !mode.curves.some((curve) => curve.kind === kind && curve.available) ||
      (derived[kind].result !== null && derived[kind].stale !== true),
  );
