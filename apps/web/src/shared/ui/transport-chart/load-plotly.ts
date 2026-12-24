import type Plotly from "plotly.js";

export type PlotlyModule = typeof Plotly;

let loading: Promise<PlotlyModule> | null = null;

/**
 * Loads Plotly once, as it is the largest part of the app. Its core holds the scatter trace, the
 * only one the charts draw, so no other trace is registered.
 */
export const loadPlotly = (): Promise<PlotlyModule> => {
  loading ??= import("./plotly").then(
    (module) => module.default,
    (error: unknown) => {
      // A failed request can succeed later, so the next chart tries again.
      loading = null;
      throw error;
    },
  );

  return loading;
};
