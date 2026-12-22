import type { Schema } from "@seeband/api-client";

import type { ModelSettings } from "@entities/fit-model/@x/session";

import { carriedNames, carryParameters } from "../carry";
import { noticeOf, withoutMode, withoutOldResult } from "./helpers";
import type { FitBounds, SessionState } from "./types";

interface ModeChange {
  from: Schema<"FitModeResponse">;
  to: Schema<"FitModeResponse">;
}

/** The settings the model had, kept for a way back to it. */
const savedSettings = (
  state: SessionState,
): SessionState["savedModelSettings"] => {
  const { selection } = state;

  return selection.model === null
    ? state.savedModelSettings
    : {
        ...state.savedModelSettings,
        [selection.model]: {
          fitMode: selection.fitMode,
          scattering: selection.scattering,
          band1Degeneracy: selection.band1Degeneracy,
          band2Degeneracy: selection.band2Degeneracy,
        },
      };
};

export const modelChosen = (
  state: SessionState,
  model: string,
  settings: ModelSettings,
  modes: ModeChange | undefined,
): SessionState | Partial<SessionState> => {
  const { selection } = state;

  if (selection.model === model) {
    return state;
  }

  return {
    ...(modes === undefined
      ? {}
      : carryParameters(state, modes.from, modes.to)),
    carryNotice:
      modes === undefined || selection.model === null
        ? null
        : noticeOf(selection.model, carriedNames(state, modes.from, modes.to)),
    savedModelSettings: savedSettings(state),
    selection: {
      ...selection,
      ...settings,
      model,
      // It belongs to the pair of bands it was set for.
      bandOffsetSlopeEvPerK: undefined,
    },
    fit: withoutOldResult(state.fit),
  };
};

export const parametersSet = (
  state: SessionState,
  fitMode: string,
  values: Record<string, number>,
  replaceable: readonly string[],
): Partial<SessionState> => ({
  parameters: { ...state.parameters, [fitMode]: values },
  parameterEdits: state.parameterEdits + 1,
  guessedParameters:
    replaceable.length === 0
      ? withoutMode(state.guessedParameters, fitMode)
      : {
          ...state.guessedParameters,
          [fitMode]: Object.fromEntries(
            replaceable.flatMap((name) =>
              values[name] === undefined ? [] : [[name, values[name]]],
            ),
          ),
        },
  fit: withoutOldResult(state.fit),
});

export const parameterSet = (
  state: SessionState,
  fitMode: string,
  name: string,
  value: number,
): Partial<SessionState> => ({
  guessedParameters: {
    ...state.guessedParameters,
    [fitMode]: Object.fromEntries(
      Object.entries(state.guessedParameters[fitMode] ?? {}).filter(
        ([parameter]) => parameter !== name,
      ),
    ),
  },
  parameters: {
    ...state.parameters,
    [fitMode]: { ...state.parameters[fitMode], [name]: value },
  },
  parameterEdits: state.parameterEdits + 1,
  fit: withoutOldResult(state.fit),
});

export const customBoundsSet = (
  state: SessionState,
  fitMode: string,
  parameter: string,
  bounds: FitBounds | null,
): Partial<SessionState> => {
  const kept = Object.entries(state.customBounds[fitMode] ?? {}).filter(
    ([name]) => name !== parameter,
  );

  return {
    customBounds: {
      ...state.customBounds,
      [fitMode]: Object.fromEntries(
        bounds === null ? kept : [...kept, [parameter, bounds]],
      ),
    },
    fit: withoutOldResult(state.fit),
  };
};

export const heldSet = (
  state: SessionState,
  {
    fitMode,
    parameter,
    held,
    defaults,
  }: {
    fitMode: string;
    parameter: string;
    held: boolean;
    defaults: readonly string[];
  },
): Partial<SessionState> => {
  const kept = (state.held[fitMode] ?? defaults).filter(
    (name) => name !== parameter,
  );

  return {
    held: {
      ...state.held,
      [fitMode]: held ? [...kept, parameter] : kept,
    },
    fit: withoutOldResult(state.fit),
  };
};

export const parametersReset = (
  state: SessionState,
  fitMode: string,
): Partial<SessionState> => ({
  guessedParameters: withoutMode(state.guessedParameters, fitMode),
  customBounds: withoutMode(state.customBounds, fitMode),
  held: Object.fromEntries(
    Object.entries(state.held).filter(([name]) => name !== fitMode),
  ),
  parameters: Object.fromEntries(
    Object.entries(state.parameters).filter(([name]) => name !== fitMode),
  ),
  selection: { ...state.selection, bandOffsetSlopeEvPerK: undefined },
  parameterResets: state.parameterResets + 1,
  parameterEdits: state.parameterEdits + 1,
  carryNotice: null,
  fit: withoutOldResult(state.fit),
});
