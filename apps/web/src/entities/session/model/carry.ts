import {
  heldOf,
  parametersForScattering,
} from "@entities/fit-model/@x/session";
import type { Schema } from "@shared/api";

import type { SessionState } from "./store";

// Each converted DPB mode owns its archived values, bounds and holds for these controls.
export const archivedDpbControls: ReadonlySet<string> = new Set([
  "A",
  "B",
  "C",
  "D",
]);

type Carried = Pick<
  SessionState,
  "parameters" | "customBounds" | "held" | "guessedParameters"
>;

type CarryState = Carried & Partial<Pick<SessionState, "selection">>;

type Mode = Schema<"FitModeResponse">;
type Parameter = Schema<"ParameterResponse">;

/** A change of the user to `name` in `fitMode`, one of the chosen model's `modes`. */
export interface ParameterChange {
  modes: readonly Mode[];
  fitMode: string;
  name: string;
}

const keepsHistoricalControls = (
  state: CarryState,
  from: string,
  to: string,
): boolean =>
  Boolean(state.selection?.legacySource) &&
  state.selection?.parameterization !== undefined &&
  from.startsWith("dpb_") &&
  to.startsWith("dpb_");

// As each mode shows them for the chosen scattering, with its overrides, such as the wide B
// of explicit DPB with ionized impurities, and the B that only that override gives dpb_s.
export const shownParameters = (state: CarryState, mode: Mode): Parameter[] =>
  parametersForScattering(
    mode,
    state.selection?.scattering ?? mode.default_scattering,
  );

export const takesBounds = (parameter: Parameter): boolean =>
  parameter.role === "fitted" && parameter.bounds_editable === true;

export const isFitted = ({ role }: Parameter): boolean => role === "fitted";

/**
 * The model's other modes that show `name` and whose parameter `takes` the user's change of it, so
 * the last change stands in each of them, whatever modes the user passes through on the way.
 */
export const modesSharing = (
  state: CarryState,
  { modes, fitMode, name }: ParameterChange,
  takes: (parameter: Parameter) => boolean,
): Mode[] =>
  modes.filter((mode) => {
    if (
      mode.id === fitMode ||
      (archivedDpbControls.has(name) &&
        keepsHistoricalControls(state, fitMode, mode.id))
    ) {
      return false;
    }
    const there = shownParameters(state, mode).find(
      (parameter) => parameter.name === name,
    );

    return there !== undefined && takes(there);
  });

export const takesValue =
  (value: number) =>
  ({ core_range }: Parameter): boolean =>
    value >= core_range.minimum && value <= core_range.maximum;

/** `change.fitMode`, and each other mode that shows the parameter and takes `value` in its range. */
export const modesTakingValue = (
  state: CarryState,
  change: ParameterChange,
  value: number,
): string[] => [
  change.fitMode,
  ...modesSharing(state, change, takesValue(value)).map(({ id }) => id),
];

/**
 * Each of `values` in `fitMode` and, as a typed value would be, in each other mode that takes it; a
 * mode whose range leaves it out keeps what it had.
 */
export const withValuesShared = (
  state: CarryState,
  { modes, fitMode }: Omit<ParameterChange, "name">,
  values: Readonly<Record<string, number>>,
): SessionState["parameters"] => {
  const next = {
    ...state.parameters,
    [fitMode]: { ...state.parameters[fitMode] },
  };
  for (const [name, value] of Object.entries(values)) {
    for (const id of modesTakingValue(state, { modes, fitMode, name }, value)) {
      next[id] = { ...next[id], [name]: value };
    }
  }

  return next;
};

const sameEntries = <T>(
  a: Readonly<Record<string, T>> | undefined,
  b: Readonly<Record<string, T>>,
  same: (x: T, y: T) => boolean = Object.is,
): boolean => {
  const left = Object.entries(a ?? {});

  return (
    left.length === Object.keys(b).length &&
    left.every(([name, value]) => name in b && same(value, b[name] as T))
  );
};

const withEntries = <T>(
  record: Readonly<Record<string, T>> | undefined,
  names: ReadonlySet<string>,
  from: Readonly<Record<string, T>>,
  same?: (x: T, y: T) => boolean,
): Record<string, T> | undefined => {
  const next = Object.fromEntries([
    ...Object.entries(record ?? {}).filter(([name]) => !names.has(name)),
    ...Object.entries(from).filter(([name]) => names.has(name)),
  ]);

  return sameEntries(record, next, same) ? record : next;
};

const withMode = <T>(
  map: Readonly<Record<string, T>>,
  id: string,
  value: T | undefined,
): Record<string, T> =>
  value === undefined || map[id] === value ? map : { ...map, [id]: value };

const sameBounds = (
  a: { lower: number; upper: number },
  b: { lower: number; upper: number },
) => a.lower === b.lower && a.upper === b.upper;

const carried = (
  { name, core_range }: Pick<Parameter, "name" | "core_range">,
  there: Parameter,
  saved: Readonly<Record<string, number>>,
  guessed: Readonly<Record<string, number>>,
): { value?: number; replaceable?: number } | null => {
  const value = saved[name] ?? core_range.default;

  // A value the new mode cannot take, such as an SPB A above its 10⁶ S/m, stays behind.
  if (value < there.core_range.minimum || value > there.core_range.maximum) {
    return null;
  }

  if (saved[name] !== undefined) {
    const guess = guessed[name];

    return guess === undefined ? { value } : { value, replaceable: guess };
  }

  // The default it showed is no one's choice, so an automatic guess may replace it, as it
  // would the new mode's own. A default both modes share stays unset, as it was.
  return core_range.default !== there.core_range.default
    ? { value, replaceable: value }
    : {};
};

const carriedValues = (
  sources: readonly Parameter[],
  target: ReadonlyMap<string, Parameter>,
  {
    saved,
    guessed,
  }: {
    saved: Readonly<Record<string, number>>;
    guessed: Readonly<Record<string, number>>;
  },
) => {
  const shared = new Set<string>();
  const values: Record<string, number> = {};
  const replaceable: Record<string, number> = {};
  for (const source of sources) {
    const there = target.get(source.name);

    if (there === undefined) {
      continue;
    }
    const carry = carried(source, there, saved, guessed);

    if (carry === null) {
      continue;
    }
    shared.add(source.name);

    if (carry.value !== undefined) {
      values[source.name] = carry.value;
    }

    if (carry.replaceable !== undefined) {
      replaceable[source.name] = carry.replaceable;
    }
  }

  return { shared, values, replaceable };
};

const plan = (state: CarryState, from: Mode, to: Mode) => {
  const target = new Map(
    shownParameters(state, to).map((parameter) => [parameter.name, parameter]),
  );
  const keepHistorical = keepsHistoricalControls(state, from.id, to.id);
  const sources = shownParameters(state, from).filter(
    // Converted sessions retain each mode's original transport controls.
    ({ name }) => !(keepHistorical && archivedDpbControls.has(name)),
  );
  const { shared, values, replaceable } = carriedValues(sources, target, {
    saved: state.parameters[from.id] ?? {},
    guessed: state.guessedParameters[from.id] ?? {},
  });
  // A mode that sets a parameter, or does not let the user bound it, has no hold or bounds of it to
  // pass on, so the target keeps its own. Within a model they already agree, as each change of the
  // user reached every mode that takes it (`modesSharing`).
  const inBoth = (test: (parameter: Parameter) => boolean): Set<string> =>
    new Set(
      sources
        .filter(({ name }) => shared.has(name))
        .filter((parameter) => {
          const there = target.get(parameter.name);

          return there !== undefined && test(parameter) && test(there);
        })
        .map(({ name }) => name),
    );
  const bounded = inBoth(takesBounds);
  const fitted = inBoth(isFitted);

  return { shared, values, replaceable, bounded, fitted };
};

/**
 * A shared name has one core unit and scale in every mode, so values need no conversion; E_F keeps
 * its number although SPB counts it from the band edge and DPB from the top of band 1. Unchanged
 * maps keep their object, so a recorded guess still holds.
 */
export const carryParameters = (
  state: CarryState,
  from: Mode,
  to: Mode,
): Carried => {
  if (from.id === to.id) {
    return state;
  }
  const { shared, values, replaceable, bounded, fitted } = plan(
    state,
    from,
    to,
  );
  const heldBefore = heldOf(state.held, to);
  const held = [
    ...heldBefore.filter((name) => !fitted.has(name)),
    ...heldOf(state.held, from).filter((name) => fitted.has(name)),
  ];
  const sameHeld =
    held.length === heldBefore.length &&
    held.every((name) => heldBefore.includes(name));

  return {
    parameters: withMode(
      state.parameters,
      to.id,
      withEntries(state.parameters[to.id], shared, values),
    ),
    customBounds: withMode(
      state.customBounds,
      to.id,
      withEntries(
        state.customBounds[to.id],
        bounded,
        state.customBounds[from.id] ?? {},
        sameBounds,
      ),
    ),
    held: sameHeld ? state.held : { ...state.held, [to.id]: held },
    guessedParameters: withMode(
      state.guessedParameters,
      to.id,
      withEntries(state.guessedParameters[to.id], shared, replaceable),
    ),
  };
};

export const carriedNames = (
  state: CarryState,
  from: Mode,
  to: Mode,
): string[] => (from.id === to.id ? [] : [...plan(state, from, to).shared]);
