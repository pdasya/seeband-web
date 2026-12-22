import type { FitRun } from "./types";

/** What the actions share outside the state: one per store, never rendered or subscribed to. */
export interface SessionTracker {
  /** Late events of an old run must not reach a newer one, or the wrong result would show. */
  run: number;
  fitMode: string | null;
  /** What the current fit was asked with, as the session can change while it runs. */
  inputs: Pick<
    FitRun,
    "selection" | "start" | "customBounds" | "held" | "data" | "interpolation"
  > | null;
  /** The id of the last single-file request; ids start at 1. */
  lastRequest: number;
}

export const createTracker = (): SessionTracker => ({
  run: 0,
  fitMode: null,
  inputs: null,
  lastRequest: 0,
});
