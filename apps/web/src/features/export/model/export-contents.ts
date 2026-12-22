import { defaultHeld } from "@entities/fit-model";
import {
  CHART_ONLY_KINDS,
  type ChartTab,
  chartTabView,
  type DerivedKind,
  hasFittedValues,
  SESSION_STRINGS,
  type SessionState,
  SWEEP_TABS,
} from "@entities/session";
import type { Schema } from "@shared/api";

import { chartCsv, hasNumbers } from "../lib/chart-data";
import { type ParametersOfFile } from "../lib/export-files";
import { recordedHolds } from "../lib/run-record";
import {
  askedKinds,
  calcOf,
  coreVersionsOf,
  type Curve,
  derivedGraphs,
  dopingSweep,
  exportContext,
  type Graph,
  type Models,
  preFitState,
  type Snapshot,
  snapshotOf,
  type Sweep,
} from "./export-requests";

const { chart: chartText } = SESSION_STRINGS;

const DRAWN_TABS: readonly ChartTab[] = [
  "power_factor",
  "hall_mobility",
  "weighted_mobility",
  ...SWEEP_TABS,
];

type Scope = "short" | "full" | "zip";

const fitRangeOf = (selection: SessionState["selection"]) =>
  selection.minTemperatureK === null || selection.maxTemperatureK === null
    ? null
    : { minK: selection.minTemperatureK, maxK: selection.maxTemperatureK };

interface DrawnInputs {
  snapshot: Snapshot;
  energy: Schema<"ModelsResponse">["energy_display"];
  header: readonly string[];
  current: Schema<"CalcResponse"> | null;
  graphs: readonly Graph[];
  failedKinds: readonly DerivedKind[];
  sweep: Sweep;
}

const tabView = (
  tab: ChartTab,
  { snapshot: { state, mode }, energy, current, graphs, sweep }: DrawnInputs,
) =>
  chartTabView(
    tab,
    mode,
    {
      data: state.data,
      interpolation: state.interpolation,
      energy,
      fitRange: fitRangeOf(state.selection),
      scattering: state.selection.scattering,
      sweepTemperatureK: state.sweepTemperatureK,
    },
    current,
    graphs.find(({ kind }) => kind === tab)?.result ?? null,
    null,
    sweep === "failed" ? null : sweep,
  );

/** A tab's table, or why there is none: its curve failed, or it has nothing to draw. */
const drawnTab = (
  tab: ChartTab,
  inputs: DrawnInputs,
): string | { failed: boolean } => {
  if (
    (inputs.sweep === "failed" && SWEEP_TABS.includes(tab)) ||
    inputs.failedKinds.some((kind) => kind === tab)
  ) {
    return { failed: true };
  }
  const view = tabView(tab, inputs);

  return view.empty === null && hasNumbers(view)
    ? chartCsv(
        view,
        view.xAxis?.title ?? chartText.temperatureAxis,
        inputs.header,
      )
    : { failed: false };
};

const drawnTables = (scope: Scope, inputs: DrawnInputs) => {
  const drawnTabs = scope === "zip" ? DRAWN_TABS : [];
  const drawn: Record<string, string> = {};
  const notDrawn: { tab: string; failed: boolean }[] = [];
  for (const tab of drawnTabs) {
    const table = drawnTab(tab, inputs);

    if (typeof table === "string") {
      drawn[tab] = table;
    } else {
      notDrawn.push({ tab, failed: table.failed });
    }
  }

  return { drawn, notDrawn };
};

/**
 * Results also asks for live curves. Keep the export to one slot rather than submitting every
 * graph at once and exceeding the API's per-client calculation admission limit.
 */
const measuredCurves = async (
  scope: Scope,
  { state, mode }: Snapshot,
  models: Models,
) => {
  const fitted = hasFittedValues(state.fit);
  // With no fit, the curve before it is that of the values in use.
  const preFit =
    scope === "short" && state.fit.status !== "idle"
      ? null
      : await calcOf(preFitState(state, mode.id), models);
  const fit = fitted ? await calcOf(state, models) : null;
  // After a failed fit the values in use are its last iteration's, which neither curve is of,
  // so they get their own.
  const inUse: Curve = fitted
    ? fit
    : state.fit.status === "idle"
      ? preFit
      : await calcOf(state, models).catch(() => "failed" as const);

  return { fitted, preFit, fit, inUse };
};

const parametersOf = ({ state, mode }: Snapshot): ParametersOfFile => ({
  selection: state.selection,
  saved: state.parameters[mode.id],
  fit: state.fit,
  held: recordedHolds(state, mode.id, defaultHeld(mode)),
});

/** Asks the server for every curve, as the client calculates nothing. */
export const exportContents = async ({
  scope,
  models,
  energy,
}: {
  scope: Scope;
  models: Models;
  energy: Schema<"ModelsResponse">["energy_display"];
}) => {
  const now = snapshotOf(models);

  if (now === null) {
    return null;
  }
  const kinds = askedKinds(scope, now);
  const { fitted, preFit, fit, inUse } = await measuredCurves(
    scope,
    now,
    models,
  );
  const { graphs, failedKinds } = await derivedGraphs(now.state, models, kinds);
  const sweep = await dopingSweep(scope, now.state, models);
  const missing = kinds.filter(
    (kind) =>
      !CHART_ONLY_KINDS.includes(kind) &&
      !graphs.some((graph) => graph.kind === kind),
  );
  const made = await exportContext(now, {
    measured: [...(preFit?.known_issues ?? []), ...(fit?.known_issues ?? [])],
    derived: graphs.flatMap(({ result }) => result.known_issues),
    coreVersions: coreVersionsOf([
      preFit,
      fit,
      ...graphs.map(({ result }) => result),
      sweep === "failed" ? null : sweep,
    ]),
    curve: inUse,
  });
  const current = inUse === "failed" ? null : inUse;
  const { drawn, notDrawn } = drawnTables(scope, {
    snapshot: now,
    energy,
    header: made.header,
    current,
    graphs,
    failedKinds,
    sweep,
  });

  return {
    ...made,
    preFit,
    fit,
    graphs: graphs.filter(({ kind }) => !CHART_ONLY_KINDS.includes(kind)),
    allGraphs: graphs,
    missing,
    notDrawn,
    drawn,
    parameters: parametersOf(now),
    current: { result: current, fitted },
  };
};

export type ExportContents = NonNullable<
  Awaited<ReturnType<typeof exportContents>>
>;
