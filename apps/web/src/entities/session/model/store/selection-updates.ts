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
  type ParameterChange,
  shownParameters,
  takesBounds,
} from "../carry";
import { noticeOf, withoutMode, withoutOldResult } from "./helpers";
import type { FitBounds, SessionState } from "./types";

/** The fit modes of the chosen model, which a change of the user reaches where they take it. */
export type Modes = readonly Schema<"FitModeResponse">[];
type Parameter = Schema<"ParameterResponse">;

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
    selection: { ...selection, ...settings, model },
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
  change: ParameterChange,
  value: number,
): Partial<SessionState> => {
  const { fitMode, name } = change;
  const ids = [
    fitMode,
    ...idsOf(
      modesSharing(
        state,
        change,
        ({ core_range }) =>
          value >= core_range.minimum && value <= core_range.maximum,
      ),
    ),
  ];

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

export const customBoundsCleared = (
  state: SessionState,
  fitMode: string,
  modes: Modes,
): Partial<SessionState> => {
  const mode = modes.find(({ id }) => id === fitMode);
  const names =
    mode === undefined
      ? []
      : shownParameters(state, mode)
          .filter(takesBounds)
          .map(({ name }) => name);

  return {
    customBounds: names.reduce(
      (bounds, name) =>
        changed(
          bounds,
          idsOf(modesSharing(state, { modes, fitMode, name }, takesBounds)),
          (entry) => withoutIfThere(entry, name),
        ),
      withoutMode(state.customBounds, fitMode),
    ),
    fit: withoutOldResult(state.fit),
  };
};

const heldFrom = (
  state: SessionState,
  modes: Modes,
  id: string,
): readonly string[] => {
  const mode = modes.find((candidate) => candidate.id === id);

  return mode === undefined ? (state.held[id] ?? []) : heldOf(state.held, mode);
};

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
    (_, id) => {
      const kept = heldFrom(state, modes, id).filter(
        (name) => name !== parameter,
      );

      return held ? [...kept, parameter] : kept;
    },
  ),
  fit: withoutOldResult(state.fit),
});

/** What Reset clears in the mode, it clears in every other mode that takes that change. */
const resetElsewhere = (
  state: SessionState,
  fitMode: string,
  modes: Modes,
  cleared: Pick<
    SessionState,
    "parameters" | "guessedParameters" | "customBounds" | "held"
  >,
) => {
  const mode = modes.find(({ id }) => id === fitMode);

  return (mode === undefined ? [] : shownParameters(state, mode)).reduce(
    (next, parameter) => {
      const { name } = parameter;
      const sharing = (takes: (parameter: Parameter) => boolean) =>
        takes(parameter)
          ? idsOf(modesSharing(state, { modes, fitMode, name }, takes))
          : [];
      const anywhere = sharing(() => true);
      const defaultFor = (id: string) =>
        modes.some(
          (candidate) =>
            candidate.id === id && defaultHeld(candidate).includes(name),
        );

      return {
        parameters: changed(next.parameters, anywhere, (entry) =>
          withoutIfThere(entry, name),
        ),
        guessedParameters: changed(next.guessedParameters, anywhere, (entry) =>
          withoutIfThere(entry, name),
        ),
        customBounds: changed(
          next.customBounds,
          sharing(takesBounds),
          (entry) => withoutIfThere(entry, name),
        ),
        held: changed(next.held, sharing(isFitted), (entry, id) =>
          entry === undefined
            ? undefined
            : [
                ...entry.filter((held) => held !== name),
                ...(defaultFor(id) ? [name] : []),
              ],
        ),
      };
    },
    cleared,
  );
};

export const parametersReset = (
  state: SessionState,
  fitMode: string,
  modes: Modes,
): Partial<SessionState> => ({
  ...resetElsewhere(state, fitMode, modes, {
    guessedParameters: withoutMode(state.guessedParameters, fitMode),
    customBounds: withoutMode(state.customBounds, fitMode),
    held: withoutMode(state.held, fitMode),
    parameters: withoutMode(state.parameters, fitMode),
  }),
  parameterResets: state.parameterResets + 1,
  parameterEdits: state.parameterEdits + 1,
  carryNotice: null,
  fit: withoutOldResult(state.fit),
});
