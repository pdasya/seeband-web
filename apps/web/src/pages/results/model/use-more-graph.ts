import { useId, useMemo, useRef } from "react";

import { sampleName } from "@entities/measurement";
import {
  bandGapForTab,
  type ChartTab,
  chartTabView,
  ENERGY_IN_K,
  type LiveCalc,
  type SessionState,
  SWEEP_TABS,
  useModels,
  useSessionStore,
} from "@entities/session";
import type { Schema } from "@shared/api";

import { usesMeasuredCurves } from "../lib/more-graph";

type ViewInputs = Parameters<typeof chartTabView>[2];

/** The chart's view, kept between renders, as a new view redraws the chart. */
const useGraphView = ({
  tab,
  mode,
  inputs,
  total,
  derived,
  swept,
}: {
  tab: ChartTab;
  mode: Schema<"FitModeResponse">;
  inputs: {
    data: SessionState["data"];
    interpolation: SessionState["interpolation"];
    bandGapK: number | undefined;
    energy: ViewInputs["energy"];
    fitRange: { minK: number; maxK: number } | null;
    scattering: string | null;
    sweepTemperatureK: number;
  };
  total: Schema<"CalcResponse"> | null;
  derived: Schema<"CalcResponse"> | null;
  swept: Schema<"DopingSweepResponse"> | null;
}) => {
  const {
    data,
    interpolation,
    bandGapK,
    energy,
    fitRange,
    scattering,
    sweepTemperatureK,
  } = inputs;

  return useMemo(
    () =>
      chartTabView(
        tab,
        mode,
        {
          data,
          interpolation,
          bandGapK,
          energy,
          fitRange,
          scattering,
          sweepTemperatureK,
        },
        total,
        derived,
        null,
        swept,
      ),
    [
      tab,
      mode,
      data,
      interpolation,
      bandGapK,
      energy,
      fitRange,
      scattering,
      sweepTemperatureK,
      total,
      derived,
      swept,
    ],
  );
};

/** What one more graph draws, read from the session and kept between renders. */
export const useMoreGraph = ({
  tab,
  mode,
  measured,
  derived,
  sweep,
}: {
  tab: ChartTab;
  mode: Schema<"FitModeResponse">;
  measured: LiveCalc;
  derived: LiveCalc;
  sweep: LiveCalc<Schema<"DopingSweepResponse">>;
}) => {
  const data = useSessionStore((state) => state.data);
  const sample = sampleName(data)?.name ?? null;
  const interpolation = useSessionStore((state) => state.interpolation);
  const parameters = useSessionStore((state) => state.parameters);
  const fit = useSessionStore((state) => state.fit);
  const minK = useSessionStore((state) => state.selection.minTemperatureK);
  const maxK = useSessionStore((state) => state.selection.maxTemperatureK);
  const scattering = useSessionStore((state) => state.selection.scattering);
  const sweepTemperatureK = useSessionStore((state) => state.sweepTemperatureK);
  const sweepTab = SWEEP_TABS.includes(tab);
  const bandGapK = bandGapForTab(tab, mode, parameters);
  // Kept between renders, as a new range redraws the chart.
  const fitRange = useMemo(
    () => (minK === null || maxK === null ? null : { minK, maxK }),
    [minK, maxK],
  );
  const { data: models } = useModels();
  const energy = models?.energy_display ?? ENERGY_IN_K;
  const plotRef = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const total = usesMeasuredCurves(tab) ? measured.result : null;
  const view = useGraphView({
    tab,
    mode,
    inputs: {
      data,
      interpolation,
      bandGapK,
      energy,
      fitRange,
      scattering,
      sweepTemperatureK,
    },
    total,
    derived: derived.result,
    swept: sweepTab ? sweep.result : null,
  });

  return {
    data,
    sample,
    fit,
    sweepTab,
    sweepTemperatureK,
    fitRange,
    plotRef,
    titleId,
    total,
    view,
  };
};
