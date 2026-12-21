import { parametersForScattering } from "@entities/fit-model/@x/session";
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

const keepsHistoricalControls = (
  state: CarryState,
  from: Schema<"FitModeResponse">,
  to: Schema<"FitModeResponse">,
): boolean =>
  Boolean(state.selection?.legacySource) &&
  state.selection?.parameterization !== undefined &&
  from.id.startsWith("dpb_") &&
  to.id.startsWith("dpb_");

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

const takesBounds = (parameter: Schema<"ParameterResponse">) =>
  parameter.role === "fitted" && parameter.bounds_editable === true;

const carried = (
  {
    name,
    core_range,
  }: Pick<Schema<"ParameterResponse">, "name" | "core_range">,
  there: Schema<"ParameterResponse">,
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
  sources: readonly Schema<"ParameterResponse">[],
  target: ReadonlyMap<string, Schema<"ParameterResponse">>,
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

const plan = (
  state: CarryState,
  from: Schema<"FitModeResponse">,
  to: Schema<"FitModeResponse">,
) => {
  // As each mode shows them for the chosen scattering, with its overrides, such as the wide B
  // of explicit DPB with ionized impurities, and the B that only that override gives dpb_s.
  const scattering = state.selection?.scattering;
  const target = new Map(
    parametersForScattering(to, scattering ?? to.default_scattering).map(
      (parameter) => [parameter.name, parameter],
    ),
  );
  const keepHistorical = keepsHistoricalControls(state, from, to);
  const sources = parametersForScattering(
    from,
    scattering ?? from.default_scattering,
  ).filter(
    // Converted sessions retain each mode's original transport controls.
    ({ name }) => !(keepHistorical && archivedDpbControls.has(name)),
  );
  const { shared, values, replaceable } = carriedValues(sources, target, {
    saved: state.parameters[from.id] ?? {},
    guessed: state.guessedParameters[from.id] ?? {},
  });
  // A mode that sets a parameter, or does not let the user bound it, has no hold or bounds of its
  // own for it to pass on, so the target keeps those the user last gave it there.
  const inBoth = (
    test: (parameter: Schema<"ParameterResponse">) => boolean,
  ): Set<string> =>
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
  const fitted = inBoth(({ role }) => role === "fitted");

  return { shared, values, replaceable, bounded, fitted };
};

/**
 * A shared name has one core unit and scale in every mode, so values need no conversion; E_F keeps
 * its number although SPB counts it from the band edge and DPB from the top of band 1. Unchanged
 * maps keep their object, so a recorded guess still holds.
 */
export const carryParameters = (
  state: CarryState,
  from: Schema<"FitModeResponse">,
  to: Schema<"FitModeResponse">,
): Carried => {
  if (from.id === to.id) {
    return state;
  }
  const { shared, values, replaceable, bounded, fitted } = plan(
    state,
    from,
    to,
  );
  const heldBefore = state.held[to.id] ?? [];
  const held = [
    ...heldBefore.filter((name) => !fitted.has(name)),
    ...(state.held[from.id] ?? []).filter((name) => fitted.has(name)),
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
  from: Schema<"FitModeResponse">,
  to: Schema<"FitModeResponse">,
): string[] => (from.id === to.id ? [] : [...plan(state, from, to).shared]);
