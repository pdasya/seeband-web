import type { Schema } from "@seeband/api-client";

import {
  defaultHeld,
  heldOf,
  type ModelSettings,
} from "@entities/fit-model/@x/session";

import {
  carriedNames,
  carryParameters,
  isFitted,
  modesSharing,
  modesTakingValue,
  type ParameterChange,
  shownParameters,
  takesBounds,
  takesValue,
} from "../carry";
import { noticeOf, withoutMode, withoutOldResult } from "./helpers";
import type { FitBounds, Modes, SessionState } from "./types";

type Parameter = Schema<"ParameterResponse">;
type ModeOf = Omit<ParameterChange, "name">;

const idsOf = (modes: Modes): string[] => modes.map(({ id }) => id);

const without = <T>(
  entry: Readonly<Record<string, T>> | undefined,
  name: string,
): Record<string, T> =>
  Object.fromEntries(
    Object.entries(entry ?? {}).filter(([key]) => key !== name),
  );

const withoutIfThere = <T>(
  entry: Readonly<Record<string, T>> | undefined,
  name: string,
): Record<string, T> | undefined =>
  entry === undefined || !(name in entry) ? undefined : without(entry, name);

/** The entry of each mode of `ids` as `change` gives it; `undefined` leaves the entry as it is. */
const changed = <T>(
  map: Readonly<Record<string, T>>,
  ids: readonly string[],
  change: (entry: T | undefined, id: string) => T | undefined,
): Record<string, T> => {
  const next = { ...map };
  for (const id of ids) {
    const value = change(map[id], id);

    if (value !== undefined) {
      next[id] = value;
    }
  }

  return next;
};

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

/**
 * The mode's whole map of values; each value the call changes also reaches the other modes that take
 * it, open to an estimate there as here when named `replaceable`.
 */
export const parametersSet = (
  state: SessionState,
  { fitMode, modes }: ModeOf,
  values: Record<string, number>,
  replaceable: readonly string[],
): Partial<SessionState> => {
  const before = state.parameters[fitMode] ?? {};
  let parameters = { ...state.parameters, [fitMode]: values };
  let guessedParameters =
    replaceable.length === 0
      ? withoutMode(state.guessedParameters, fitMode)
      : {
          ...state.guessedParameters,
          [fitMode]: Object.fromEntries(
            replaceable.flatMap((name) =>
              values[name] === undefined ? [] : [[name, values[name]]],
            ),
          ),
        };
  for (const [name, value] of Object.entries(values)) {
    if (before[name] === value) {
      continue;
    }
    const others = idsOf(
      modesSharing(state, { modes, fitMode, name }, takesValue(value)),
    );
    parameters = changed(parameters, others, (entry) => ({
      ...entry,
      [name]: value,
    }));
    guessedParameters = changed(guessedParameters, others, (entry) =>
      replaceable.includes(name)
        ? { ...entry, [name]: value }
        : withoutIfThere(entry, name),
    );
  }

  return {
    parameters,
    parameterEdits: state.parameterEdits + 1,
    guessedParameters,
    fit: withoutOldResult(state.fit),
  };
};

export const parameterSet = (
  state: SessionState,
  change: ParameterChange,
  value: number,
): Partial<SessionState> => {
  const { fitMode, name } = change;
  const ids = modesTakingValue(state, change, value);

  return {
    guessedParameters: changed(state.guessedParameters, ids, (entry, id) =>
      entry === undefined && id !== fitMode ? undefined : without(entry, name),
    ),
    parameters: changed(state.parameters, ids, (entry) => ({
      ...entry,
      [name]: value,
    })),
    parameterEdits: state.parameterEdits + 1,
    fit: withoutOldResult(state.fit),
  };
};

export const customBoundsSet = (
  state: SessionState,
  change: ParameterChange,
  bounds: FitBounds | null,
): Partial<SessionState> => {
  const { fitMode, name } = change;

  return {
    customBounds: changed(
      state.customBounds,
      [fitMode, ...idsOf(modesSharing(state, change, takesBounds))],
      (entry, id) =>
        bounds !== null
          ? { ...without(entry, name), [name]: bounds }
          : entry === undefined && id !== fitMode
            ? undefined
            : without(entry, name),
    ),
    fit: withoutOldResult(state.fit),
  };
};

/** Each parameter `fitMode` shows that `takes` the change, with the other modes it reaches. */
const reach = (
  state: SessionState,
  { fitMode, modes }: ModeOf,
  takes: (parameter: Parameter) => boolean,
): { name: string; others: Modes }[] => {
  const mode = modes.find(({ id }) => id === fitMode);

  return (mode === undefined ? [] : shownParameters(state, mode))
    .filter(takes)
    .map(({ name }) => ({
      name,
      others: modesSharing(state, { modes, fitMode, name }, takes),
    }));
};

/** Without `fitMode`'s entry, and without its parameters that `takes` the change in the others. */
const clearedFrom = <T>(
  map: Record<string, Record<string, T>>,
  state: SessionState,
  mode: ModeOf,
  takes: (parameter: Parameter) => boolean,
): Record<string, Record<string, T>> =>
  reach(state, mode, takes).reduce(
    (next, { name, others }) =>
      changed(next, idsOf(others), (entry) => withoutIfThere(entry, name)),
    withoutMode(map, mode.fitMode),
  );

/** Without `fitMode`'s holds, so it starts from its defaults, and each other mode back to its own. */
const holdsReset = (state: SessionState, mode: ModeOf): SessionState["held"] =>
  reach(state, mode, isFitted).reduce(
    (next, { name, others }) => {
      const byDefault = new Set(
        idsOf(others.filter((other) => defaultHeld(other).includes(name))),
      );

      return changed(next, idsOf(others), (entry, id) =>
        entry === undefined
          ? undefined
          : [
              ...entry.filter((held) => held !== name),
              ...(byDefault.has(id) ? [name] : []),
            ],
      );
    },
    withoutMode(state.held, mode.fitMode),
  );

export const customBoundsCleared = (
  state: SessionState,
  mode: ModeOf,
): Partial<SessionState> => ({
  customBounds: clearedFrom(state.customBounds, state, mode, takesBounds),
  fit: withoutOldResult(state.fit),
});

export const heldSet = (
  state: SessionState,
  {
    fitMode,
    parameter,
    held,
    modes,
  }: {
    fitMode: string;
    parameter: string;
    held: boolean;
    modes: Modes;
  },
): Partial<SessionState> => ({
  held: changed(
    state.held,
    [
      fitMode,
      ...idsOf(
        modesSharing(state, { modes, fitMode, name: parameter }, isFitted),
      ),
    ],
    (entry, id) => {
      // A mode with no holds of its own shows its defaults, which the change keeps.
      const mode = modes.find((candidate) => candidate.id === id);
      const kept = (
        mode === undefined ? (entry ?? []) : heldOf(state.held, mode)
      ).filter((name) => name !== parameter);

      return held ? [...kept, parameter] : kept;
    },
  ),
  fit: withoutOldResult(state.fit),
});

/** What Reset clears in the mode, it clears in every other mode that takes that change. */
export const parametersReset = (
  state: SessionState,
  mode: ModeOf,
): Partial<SessionState> => ({
  parameters: clearedFrom(state.parameters, state, mode, () => true),
  guessedParameters: clearedFrom(
    state.guessedParameters,
    state,
    mode,
    () => true,
  ),
  selection: { ...state.selection, bandOffsetSlopeEvPerK: undefined },
  customBounds: clearedFrom(state.customBounds, state, mode, takesBounds),
  held: holdsReset(state, mode),
  parameterResets: state.parameterResets + 1,
  parameterEdits: state.parameterEdits + 1,
  carryNotice: null,
  fit: withoutOldResult(state.fit),
});
