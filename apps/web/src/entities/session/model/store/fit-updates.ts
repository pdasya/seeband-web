import type { FitEvent } from "@shared/api";

import { bestSoFar } from "../best-so-far";
import {
  afterEvent,
  currentGuess,
  withFitGuesses,
  withFitValues,
} from "./helpers";
import type { SessionTracker } from "./tracker";
import { MAX_RUNS, type SessionState } from "./types";

export const fitInputs = (
  state: SessionState,
  fitMode: string | undefined,
  start: Record<string, number> | undefined,
): SessionTracker["inputs"] =>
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

export const requestedFit = (
  state: SessionState,
  start: Record<string, number> | undefined,
): Partial<SessionState> => {
  const guess = currentGuess(state);
  const sameModel = state.guess?.model === state.selection.model;

  return {
    restored: null,
    fermiEnergyNotes: null,
    fit: { status: "waiting" },
    fitStartValues: start ?? null,
    fitStartNumerical:
      guess?.kind === "applied" && !guess.netRange && sameModel,
    fitStartNet:
      guess?.kind === "applied" && sameModel ? (guess.netRange ?? null) : null,
  };
};

const keptRuns = (
  state: SessionState,
  tracker: Pick<SessionTracker, "fitMode" | "inputs">,
  event: FitEvent,
  parameters: SessionState["parameters"],
): SessionState["runs"] => {
  const mode = tracker.fitMode;
  const { inputs } = tracker;

  return event.type === "done" &&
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
};

type FitTracker = Pick<SessionTracker, "fitMode" | "modes" | "inputs">;

export const afterFitEvent = (
  state: SessionState,
  tracker: FitTracker,
  event: FitEvent,
): Partial<SessionState> => {
  const parameters = withFitValues(state, tracker, event);
  const fit = afterEvent(state.fit, event);
  const runs = keptRuns(state, tracker, event, parameters);

  return {
    fit,
    parameters,
    guessedParameters: withFitGuesses(state, parameters),
    parameterEdits:
      parameters === state.parameters
        ? state.parameterEdits
        : state.parameterEdits + 1,
    runs,
  };
};

type RunningFit = Extract<SessionState["fit"], { status: "running" }>;

const stoppedRunning = (
  state: SessionState,
  fit: RunningFit,
  tracker: FitTracker,
): Partial<SessionState> => {
  const trace = fit.trace ?? [];
  const kept = bestSoFar(trace);
  const point = kept === null ? undefined : trace[kept];

  if (kept === null || point === undefined) {
    return { fit: { ...fit, status: "stopped" } };
  }
  // The engine sends starts worse than an earlier one too: a stop keeps the best so far.
  const parameters = withFitValues(state, tracker, {
    type: "iteration",
    iteration: point.iteration,
    parameters: point.parameters,
  });

  return {
    fit: {
      ...fit,
      status: "stopped",
      lastParameters: point.parameters,
      kept,
    },
    parameters,
    guessedParameters: withFitGuesses(state, parameters),
    parameterEdits:
      parameters === state.parameters
        ? state.parameterEdits
        : state.parameterEdits + 1,
  };
};

export const stoppedFit = (
  state: SessionState,
  tracker: FitTracker,
): SessionState | Partial<SessionState> => {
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

  return state.fit.status === "running"
    ? stoppedRunning(state, state.fit, tracker)
    : state;
};
