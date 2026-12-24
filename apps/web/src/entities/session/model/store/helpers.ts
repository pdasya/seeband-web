import type { Schema } from "@seeband/api-client";

import type { Selection } from "@entities/fit-model/@x/session";
import type { InterpolationState } from "@entities/measurement/@x/session";
import type { FitEvent, Quantity } from "@shared/api";

import { withValuesShared } from "../carry";
import type { SessionTracker } from "./tracker";
import type {
  CarryNotice,
  DataSourceFiles,
  FitData,
  FitState,
  GuessOutcome,
  HallSignConflict,
  SessionState,
  SignConflictSeen,
} from "./types";

export const filesToKeep = ({
  data,
  singleFile,
}: DataSourceFiles): DataSourceFiles | null => {
  if (singleFile?.loading === true && singleFile.table === null) {
    return null;
  }

  return {
    data,
    singleFile:
      singleFile === null
        ? null
        : {
            ...singleFile,
            mapping: singleFile.table?.mapping ?? singleFile.mapping,
            loading: false,
            // No later answer belongs to it, as ids of requests start at 1.
            request: 0,
          },
  };
};

export const conflictSeen = (
  state: SessionState,
  outcome: GuessOutcome,
  seebeck: Schema<"MeasurementResponse">,
): SignConflictSeen | null => {
  const code = outcome.warnings.find(
    (warning): warning is HallSignConflict =>
      warning === "hall_positive_on_n" || warning === "hall_negative_on_p",
  );
  const hall = state.data.hall?.measurement;

  return code === undefined || hall === undefined
    ? null
    : { code, seebeck, hallTemperatures: hall.temperature_k };
};

export const withoutMode = <T>(
  values: Record<string, T>,
  fitMode: string,
): Record<string, T> =>
  Object.fromEntries(
    Object.entries(values).filter(([name]) => name !== fitMode),
  );

export const withoutValues = (
  interpolation: InterpolationState,
): InterpolationState => ({
  ...interpolation,
  values: {},
  failed: [],
  failure: null,
});

export const isFitActive = (fit: FitState): boolean =>
  fit.status === "waiting" || fit.status === "running";

export const withoutOldResult = (fit: FitState): FitState =>
  isFitActive(fit) ? fit : { status: "idle" };

export const selectionChange = (
  state: SessionState,
  selection: Partial<Selection>,
): Partial<SessionState> => ({
  selection: { ...state.selection, ...selection },
  ...(selection.scattering !== undefined &&
  selection.scattering !== state.selection.scattering
    ? { guess: null }
    : {}),
  fit: withoutOldResult(state.fit),
});

export const noticeOf = (
  fromModel: string,
  names: readonly string[],
): CarryNotice | null => (names.length === 0 ? null : { fromModel, names });

/** A fit's values reach every mode of its model that takes them, as typed values would. */
export const withFitValues = (
  state: SessionState,
  {
    fitMode,
    modes,
    inputs,
  }: Pick<SessionTracker, "fitMode" | "modes" | "inputs">,
  event: FitEvent,
): SessionState["parameters"] => {
  const values =
    event.type === "iteration"
      ? event.parameters
      : event.type === "done"
        ? event.result.parameters
        : null;

  if (fitMode === null || values === null) {
    return state.parameters;
  }
  const finite: Record<string, number> = {};
  for (const [name, value] of Object.entries(values)) {
    if (value !== null) {
      finite[name] = value;
    }
  }

  // The modes show the parameters of the scattering the fit ran with.
  return withValuesShared(
    { ...state, selection: inputs?.selection ?? state.selection },
    { fitMode, modes },
    finite,
  );
};

/**
 * In each mode they reached, a fit's values may be replaced by the next estimate; typed values it
 * left stay the user's.
 */
export const withFitGuesses = (
  state: SessionState,
  parameters: SessionState["parameters"],
): SessionState["guessedParameters"] => {
  if (parameters === state.parameters) {
    return state.guessedParameters;
  }
  const next = { ...state.guessedParameters };
  for (const [id, entry] of Object.entries(parameters)) {
    const before = state.parameters[id];

    if (entry === before) {
      continue;
    }
    const guessed = { ...next[id] };
    for (const [name, value] of Object.entries(entry)) {
      if (before?.[name] !== value || guessed[name] !== undefined) {
        guessed[name] = value;
      }
    }
    next[id] = guessed;
  }

  return next;
};

type IterationEvent = Extract<FitEvent, { type: "iteration" }>;

/** A point of the χ² trace, when the event carries all that one needs. */
const tracePoint = (event: IterationEvent) => {
  const { chi2, stage, elapsed_s: elapsedS } = event;

  return chi2 === null ||
    chi2 === undefined ||
    stage === null ||
    stage === undefined ||
    elapsedS === null ||
    elapsedS === undefined
    ? undefined
    : {
        iteration: event.iteration,
        chi2,
        stage,
        start: event.start ?? null,
        elapsedS,
        parameters: event.parameters,
      };
};

const iterationFit = (fit: FitState, event: IterationEvent): FitState => {
  const before = fit.status === "running" ? (fit.trace ?? []) : [];
  const point = tracePoint(event);
  const trace = point === undefined ? undefined : [...before, point];

  return {
    status: "running",
    iteration: event.iteration,
    lastParameters: event.parameters,
    ...(event.start == null ? {} : { lastStart: event.start }),
    ...(trace === undefined ? {} : { trace }),
  };
};

export const afterEvent = (fit: FitState, event: FitEvent): FitState => {
  switch (event.type) {
    case "started":
      return {
        status: "running",
        iteration: null,
        lastParameters: null,
      };
    case "iteration":
      return iterationFit(fit, event);
    case "done":
      return fit.status === "running" && fit.trace !== undefined
        ? { status: "done", result: event.result, trace: fit.trace }
        : { status: "done", result: event.result };
    case "error":
      return { status: "failed", failure: event.error };
    default:
      return fit;
  }
};

export const currentGuess = (
  state: Pick<SessionState, "guess" | "data" | "parameters" | "selection">,
): GuessOutcome | null => {
  const { guess } = state;

  if (guess === null || state.data.seebeck?.measurement !== guess.measurement) {
    return null;
  }

  if (guess.outcome.kind === "applied") {
    if (guess.parameters !== state.parameters) {
      return null;
    }

    if (
      guess.outcome.fitModes !== undefined &&
      !guess.outcome.fitModes.includes(state.selection.fitMode ?? "")
    ) {
      return guess.unchanged;
    }
  }

  return guess.outcome;
};

export const readsFiles = (
  state: Pick<SessionState, "slotsReading" | "singleFile">,
): boolean =>
  state.slotsReading.length > 0 || state.singleFile?.loading === true;

export const holdsFiles = (
  state: Pick<SessionState, "data" | "singleFile" | "otherSource">,
): boolean => {
  const { data, singleFile, otherSource } = state;

  return (
    Object.keys(data).length > 0 ||
    singleFile?.table != null ||
    (otherSource !== null &&
      (Object.keys(otherSource.data).length > 0 ||
        otherSource.singleFile?.table != null))
  );
};

/** With the switch on, no usable finite values gives null rather than the measured data. */
export const fitData = (
  state: Pick<SessionState, "data" | "interpolation">,
  quantity: Quantity,
): FitData | null => {
  const entry = state.data[quantity];

  if (entry === undefined) {
    return null;
  }

  if (!state.interpolation.enabled) {
    const { temperature_k, values } = entry.measurement;

    return { temperature_k, values, extrapolated: entry.extrapolated };
  }

  if (state.interpolation.loading) {
    return null;
  }
  const result = state.interpolation.values[quantity];

  if (result?.values.some((value) => value === null) !== false) {
    return null;
  }

  return {
    temperature_k: result.temperature_k,
    values: result.values as number[],
    extrapolated: result.extrapolated,
  };
};
