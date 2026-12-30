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
import type {
  FitFailure,
  FitRun,
  FitState,
  Modes,
  SessionState,
} from "./types";

export interface FitSlice {
  fit: FitState;
  fitStartNet: Schema<"NetRange"> | null;
  fitStartNumerical: boolean;
  /** In core units. */
  fitStartValues: Record<string, number> | null;
  /** In memory only, at most `MAX_RUNS`, each kept as it was when it ended. */
  runs: readonly FitRun[];

  clearResults: () => void;
  /** `modes`: those of the fit's model, which its values reach (`setParameter`). */
  fitRequested: (request?: {
    fitMode: string;
    modes: Modes;
    start?: Record<string, number>;
  }) => number;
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
        fermiEnergyNotes: null,
      }));
    },
    fitRequested: (request) => {
      tracker.run += 1;
      tracker.fitMode = request?.fitMode ?? null;
      tracker.modes = request?.modes ?? [];
      set((state) => {
        tracker.inputs = fitInputs(state, request?.fitMode, request?.start);

        return requestedFit(state, request?.start);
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
        run !== tracker.run ? state : stoppedFit(state, tracker),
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
