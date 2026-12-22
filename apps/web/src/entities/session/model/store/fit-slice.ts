import type { Schema } from "@seeband/api-client";
import type { StateCreator } from "zustand";

import type { FitEvent } from "@shared/api";

import {
  afterFitEvent,
  fitInputs,
  requestedFit,
  stoppedFit,
} from "./fit-updates";
import { isFitActive } from "./helpers";
import type { SessionTracker } from "./tracker";
import type { FitFailure, FitRun, FitState, SessionState } from "./types";

export interface FitSlice {
  fit: FitState;
  fitStartNet: Schema<"NetRange"> | null;
  fitStartNumerical: boolean;
  /** In core units. */
  fitStartValues: Record<string, number> | null;
  /** In memory only, at most `MAX_RUNS`, each kept as it was when it ended. */
  runs: readonly FitRun[];

  clearResults: () => void;
  fitRequested: (fitMode?: string, start?: Record<string, number>) => number;
  fitEvent: (run: number, event: FitEvent) => void;
  fitStopped: (run: number) => void;
  fitFailed: (run: number, failure: FitFailure) => void;
}

export const createFitSlice =
  (tracker: SessionTracker): StateCreator<SessionState, [], [], FitSlice> =>
  (set) => ({
    fit: { status: "idle" },
    fitStartNet: null,
    fitStartNumerical: false,
    fitStartValues: null,
    runs: [],

    clearResults: () => {
      set((state) => ({
        fit: isFitActive(state.fit) ? state.fit : { status: "idle" },
        runs: [],
        restored: null,
      }));
    },
    fitRequested: (fitMode, start) => {
      tracker.run += 1;
      tracker.fitMode = fitMode ?? null;
      set((state) => {
        tracker.inputs = fitInputs(state, fitMode, start);

        return requestedFit(state, start);
      });

      return tracker.run;
    },
    // An event after a stop belongs to a fit that no longer counts.
    fitEvent: (run, event) => {
      set((state) =>
        run !== tracker.run || !isFitActive(state.fit)
          ? state
          : afterFitEvent(state, tracker, event),
      );
    },
    fitStopped: (run) => {
      set((state) =>
        run !== tracker.run ? state : stoppedFit(state, tracker.fitMode),
      );
    },
    fitFailed: (run, failure) => {
      set((state) =>
        run === tracker.run && isFitActive(state.fit)
          ? { fit: { status: "failed", failure } }
          : state,
      );
    },
  });
