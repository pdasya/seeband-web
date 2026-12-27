import {
  type ChartTab,
  type chartTabView,
  drawsMeasuredCurves,
  type FitState,
  type LiveCalc,
  PAIRED_POINT_TABS,
  resultIssues,
  SESSION_STRINGS,
  type SessionState,
  SWEEP_TABS,
} from "@entities/session";
import type { Schema } from "@shared/api";
import { failureText } from "@widgets/chart-grid";

type Mode = Schema<"FitModeResponse">;
type View = ReturnType<typeof chartTabView>;
type Issues = ReturnType<typeof resultIssues>;

export const MORE_GRAPHS: readonly ChartTab[] = [
  "chemical_potential",
  "bands",
  "carrier_concentration",
  "lorenz_number",
  "thermal_conductivity",
  "bipolar_thermal_conductivity",
  "power_factor",
  "hall_mobility",
  "weighted_mobility",
  "pisarenko",
  "jonker",
];

export const NOTHING: LiveCalc = { result: null, busy: false, error: null };

export const savedAsDrawn = (tab: ChartTab): boolean =>
  SWEEP_TABS.includes(tab) || PAIRED_POINT_TABS.includes(tab);

export const usesMeasuredCurves = (tab: ChartTab): boolean =>
  tab === "bands" || tab === "conductivity" || PAIRED_POINT_TABS.includes(tab);

const measuredOnly = (mode: Mode, id: string): boolean => {
  const issue = mode.known_issues.find((known) => known.id === id);

  return issue?.condition === "fit_result" && issue.columns.length > 0;
};

/** The issues this chart shows, of its own curves and of the fit's values. */
export const graphIssues = ({
  tab,
  mode,
  view,
  fit,
  measured,
  derived,
}: {
  tab: ChartTab;
  mode: Mode;
  view: View;
  fit: FitState;
  measured: LiveCalc;
  derived: LiveCalc;
}): Issues => {
  const drawn = view.empty === null;
  const own = drawn ? (derived.result?.known_issues ?? []) : [];
  // An issue of the fit itself, with no quantity of its own, applies to every curve of its values.
  const fitIssues =
    drawn && fit.status === "done" ? fit.result.known_issues : [];

  return resultIssues(mode, {
    fit: fitIssues,
    measured:
      drawn && tab === "bands" ? (measured.result?.known_issues ?? []) : [],
    derived: own,
  }).filter(
    ({ id, quantities, place }) =>
      !measuredOnly(mode, id) &&
      (own.includes(id) || place === "fit" || quantities.includes("seebeck")),
  );
};

interface Sources {
  tab: ChartTab;
  mode: Mode;
  data: SessionState["data"];
  measured: LiveCalc;
  derived: LiveCalc;
  sweep: LiveCalc<Schema<"DopingSweepResponse">>;
}

// Only what this chart draws from: paired points need the ρ data. Each failure shows, so one
// hides no other.
const fromMeasured = ({ tab, mode, data }: Sources): boolean =>
  savedAsDrawn(tab)
    ? drawsMeasuredCurves(tab, mode, data)
    : usesMeasuredCurves(tab);

const sourcesOf = (sources: Sources): LiveCalc<unknown>[] => {
  const { tab, measured, derived, sweep } = sources;

  if (SWEEP_TABS.includes(tab)) {
    return [sweep];
  }

  return [derived, ...(fromMeasured(sources) ? [measured] : [])];
};

export const graphFailures = (sources: Sources): string[] => [
  ...new Set(
    sourcesOf(sources).flatMap(({ error }) =>
      error === null ? [] : [failureText(error)],
    ),
  ),
];

export const graphBusy = (sources: Sources): boolean => {
  const { tab, measured, derived, sweep } = sources;

  if (SWEEP_TABS.includes(tab)) {
    return sweep.busy;
  }

  return derived.busy || (fromMeasured(sources) && measured.busy);
};

/** Not yet, or not at all, the curves of the current values. */
export const graphBehind = (sources: Sources): boolean =>
  sourcesOf(sources).some(({ behind }) => behind === true);

export const graphOutdated = (sources: Sources): boolean =>
  sourcesOf(sources).some(({ outdated }) => outdated === true);

/** The x axis of a chart: temperature with the fit range, unless the view draws another. */
export const xAxisProps = (
  view: View,
  fitRange: { minK: number; maxK: number } | null,
) => ({
  fitRange: view.xAxis === undefined ? fitRange : null,
  xAxisTitle: view.xAxis?.title ?? SESSION_STRINGS.chart.temperatureAxis,
  xAxisScale: view.xAxis?.scale ?? true,
  xAxisSpan: view.xAxis?.span ?? null,
  xAxisLog: view.xAxis?.log ?? false,
});

/** The curves saved as data: on the bands chart the total S goes with them. */
export const exportedCurves = ({
  tab,
  answer,
  total,
}: {
  tab: ChartTab;
  answer: Schema<"CalcResponse"> | null;
  total: Schema<"CalcResponse"> | null;
}): { name: string; values: (number | null)[] }[] | null => {
  if (answer === null) {
    return null;
  }
  const totalS = total?.curves.seebeck_v_per_k;

  return [
    ...(tab === "bands" && totalS !== undefined
      ? [{ name: "seebeck_v_per_k", values: totalS }]
      : []),
    ...Object.entries(answer.curves).map(([name, values]) => ({
      name,
      values,
    })),
  ];
};
