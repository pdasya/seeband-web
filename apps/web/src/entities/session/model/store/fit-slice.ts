import type { Schema } from "@seeband/api-client";
import type { StateCreator } from "zustand";

import type { FitEvent } from "@shared/api";

import { bestSoFar } from "../best-so-far";
import {
  afterEvent,
  currentGuess,
  isFitActive,
  withFitGuesses,
  withFitValues,
} from "./helpers";
import type { SessionTracker } from "./tracker";
import {
  type FitFailure,
  type FitRun,
  type FitState,
  MAX_RUNS,
  type SessionState,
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
        const guess = currentGuess(state);
        tracker.inputs =
          fitMode === undefined
            ? null
            : {
                selection: state.selection,
                start: start ?? null,
                customBounds: state.customBounds[fitMode] ?? {},
                held: state.held[fitMode] ?? [],
                data: state.data,
                interpolation: state.interpolation,
              };

        return {
          restored: null,
          fit: { status: "waiting" },
          fitStartValues: start ?? null,
          fitStartNumerical:
            guess?.kind === "applied" &&
            !guess.netRange &&
            state.guess?.model === state.selection.model,
          fitStartNet:
            guess?.kind === "applied" &&
            state.guess?.model === state.selection.model
              ? (guess.netRange ?? null)
              : null,
        };
      });

      return tracker.run;
    },
    // An event after a stop belongs to a fit that no longer counts.
    fitEvent: (run, event) => {
      set((state) => {
        if (run !== tracker.run || !isFitActive(state.fit)) {
          return state;
        }
        const parameters = withFitValues(
          state.parameters,
          tracker.fitMode,
          event,
        );
        const fit = afterEvent(state.fit, event);
        const mode = tracker.fitMode;
        const { inputs } = tracker;
        const kept =
          event.type === "done" &&
          event.result.status !== "failed" &&
          mode !== null &&
          inputs !== null
            ? [
                ...state.runs,
                {
                  ...inputs,
                  number: (state.runs.at(-1)?.number ?? 0) + 1,
                  finishedAt: new Date().toISOString(),
                  parameters: parameters[mode] ?? {},
                  result: event.result,
                },
              ].slice(-MAX_RUNS)
            : state.runs;

        return {
          fit,
          parameters,
          guessedParameters: withFitGuesses(state, parameters, mode),
          parameterEdits:
            parameters === state.parameters
              ? state.parameterEdits
              : state.parameterEdits + 1,
          runs: kept,
        };
      });
    },
    fitStopped: (run) => {
      set((state) => {
        if (run !== tracker.run) {
          return state;
        }

        if (state.fit.status === "waiting") {
          return {
            fit: {
              ...state.fit,
              status: "stopped",
              iteration: null,
              lastParameters: null,
            },
          };
        }

        if (state.fit.status === "running") {
          const trace = state.fit.trace ?? [];
          const kept = bestSoFar(trace);
          const point = kept === null ? undefined : trace[kept];

          if (kept === null || point === undefined) {
            return { fit: { ...state.fit, status: "stopped" } };
          }
          // The engine sends starts worse than an earlier one too: a stop keeps the best so far.
          const parameters = withFitValues(state.parameters, tracker.fitMode, {
            type: "iteration",
            iteration: point.iteration,
            parameters: point.parameters,
          });

          return {
            fit: {
              ...state.fit,
              status: "stopped",
              lastParameters: point.parameters,
              kept,
            },
            parameters,
            parameterEdits:
              parameters === state.parameters
                ? state.parameterEdits
                : state.parameterEdits + 1,
          };
        }

        return state;
      });
    },
    fitFailed: (run, failure) => {
      set((state) =>
        run === tracker.run && isFitActive(state.fit)
          ? { fit: { status: "failed", failure } }
          : state,
      );
    },
  });
