import type { StateCreator } from "zustand";

import {
  type ChartTab,
  INITIAL_CHART_PANELS,
  INITIAL_SWEEP_TEMPERATURE_K,
  type SessionState,
} from "./types";

export interface ViewSlice {
  chartPanels: readonly ChartTab[];
  sweepTemperatureK: number;

  setChartPanel: (index: number, tab: ChartTab) => void;
  setSweepTemperature: (temperatureK: number) => void;
}

export const createViewSlice: StateCreator<SessionState, [], [], ViewSlice> = (
  set,
) => ({
  chartPanels: INITIAL_CHART_PANELS,
  sweepTemperatureK: INITIAL_SWEEP_TEMPERATURE_K,

  setSweepTemperature: (temperatureK) => {
    set({ sweepTemperatureK: temperatureK });
  },
  setChartPanel: (index, tab) => {
    set((state) => ({
      chartPanels: state.chartPanels.map((old, at) =>
        at === index ? tab : old,
      ),
    }));
  },
});
