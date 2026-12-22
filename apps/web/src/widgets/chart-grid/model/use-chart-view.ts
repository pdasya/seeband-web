import { useMemo } from "react";

import { compositionBands, isComposition } from "@entities/fit-model";
import {
  bandGapForTab,
  type ChartTab,
  chartTabView,
  compositionEdgesForTab,
  type LiveCalc,
  type LiveCurves,
  type SessionState,
} from "@entities/session";

import { measuredCurvesFor } from "../lib/panel-status";

type ViewState = Parameters<typeof chartTabView>[2];
type Mode = Parameters<typeof chartTabView>[1];
type SelectionKey =
  | "minTemperatureK"
  | "maxTemperatureK"
  | "scattering"
  | "parameterization"
  | "model"
  | "bandConfiguration";
type Selection = { [Key in SelectionKey]: SessionState["selection"][Key] };

const fitRangeOf = (
  selection: Selection,
): NonNullable<ViewState["fitRange"]> | null =>
  selection.minTemperatureK === null || selection.maxTemperatureK === null
    ? null
    : {
        minK: selection.minTemperatureK,
        maxK: selection.maxTemperatureK,
      };

const compositionState = ({
  threeBand,
  bands,
  bandEdgesK,
}: {
  threeBand: boolean;
  bands: NonNullable<ViewState["bands"]>;
  bandEdgesK: ViewState["bandEdgesK"] | undefined;
}): Partial<ViewState> =>
  threeBand
    ? {
        parameterization: "band_composition_v1" as const,
        bands,
        ...(bandEdgesK !== undefined ? { bandEdgesK } : {}),
      }
    : {};

const explicitDpbState = (selection: Selection): Partial<ViewState> =>
  selection.parameterization !== undefined && selection.model === "dpb"
    ? {
        bandConfiguration: selection.bandConfiguration,
        parameterization: selection.parameterization,
      }
    : {};

const viewState = ({
  base,
  selection,
  composition,
}: {
  base: Pick<
    ViewState,
    "data" | "interpolation" | "bandGapK" | "energy" | "sweepTemperatureK"
  >;
  selection: Selection;
  composition: Parameters<typeof compositionState>[0];
}): ViewState => ({
  ...base,
  temperatureRangeSet:
    selection.minTemperatureK !== null && selection.maxTemperatureK !== null,
  fitRange: fitRangeOf(selection),
  scattering: selection.scattering,
  ...compositionState(composition),
  ...explicitDpbState(selection),
});

const answersOnTab = ({
  tab,
  live,
  sweepTab,
}: {
  tab: ChartTab;
  live: LiveCurves;
  sweepTab: boolean;
}) => ({
  measuredCurves: measuredCurvesFor(tab, live.measured),
  diagramResult: tab === "band_diagram" ? live.diagram.result : null,
  sweepResult: sweepTab ? live.sweep.result : null,
});

const useComposition = ({
  selection,
  tab,
  mode,
  parameters,
}: {
  selection: SessionState["selection"];
  tab: ChartTab;
  mode: Mode;
  parameters: SessionState["parameters"];
}) => {
  const threeBand = isComposition(selection);
  const compositionList = useMemo(
    () =>
      compositionBands({
        model: selection.model,
        ...(selection.bands === undefined ? {} : { bands: selection.bands }),
      }),
    [selection.model, selection.bands],
  );
  const bandEdgesK = useMemo(
    () =>
      threeBand ? compositionEdgesForTab(tab, mode, parameters) : undefined,
    [threeBand, tab, mode, parameters],
  );

  return { threeBand, compositionList, bandEdgesK };
};

interface ChartViewInputs {
  tab: ChartTab;
  mode: Mode;
  energy: ViewState["energy"];
  state: Pick<
    SessionState,
    "data" | "interpolation" | "parameters" | "selection" | "sweepTemperatureK"
  >;
  live: LiveCurves;
  derived: LiveCalc;
  sweepTab: boolean;
}

/** The view of one chart tab, from the session's state and the answers it draws. */
export const useChartView = ({
  tab,
  mode,
  energy,
  state: { data, interpolation, parameters, selection, sweepTemperatureK },
  live,
  derived,
  sweepTab,
}: ChartViewInputs) => {
  const bandGapK = bandGapForTab(tab, mode, parameters, selection);
  const { measuredCurves, diagramResult, sweepResult } = answersOnTab({
    tab,
    live,
    sweepTab,
  });
  const {
    minTemperatureK,
    maxTemperatureK,
    scattering,
    parameterization,
    model,
    bandConfiguration,
  } = selection;
  const { threeBand, compositionList, bandEdgesK } = useComposition({
    selection,
    tab,
    mode,
    parameters,
  });

  return useMemo(
    () =>
      chartTabView(
        tab,
        mode,
        viewState({
          base: { data, interpolation, bandGapK, energy, sweepTemperatureK },
          selection: {
            minTemperatureK,
            maxTemperatureK,
            scattering,
            parameterization,
            model,
            bandConfiguration,
          },
          composition: { threeBand, bands: compositionList, bandEdgesK },
        }),
        measuredCurves,
        derived.result,
        diagramResult,
        sweepResult,
      ),
    [
      tab,
      mode,
      data,
      interpolation,
      bandGapK,
      energy,
      minTemperatureK,
      maxTemperatureK,
      measuredCurves,
      derived.result,
      diagramResult,
      sweepResult,
      scattering,
      sweepTemperatureK,
      parameterization,
      model,
      bandConfiguration,
      threeBand,
      compositionList,
      bandEdgesK,
    ],
  );
};
