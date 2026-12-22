import { visibleParameters } from "@entities/fit-model";
import { type HallSignConflict, type SessionState } from "@entities/session";
import { type Schema } from "@shared/api";

type FitMode = Schema<"ModelResponse">["fit_modes"][number];

/** The selected mode first, then the others that have S and all their data, most data first. */
export const modeOrder = (
  state: SessionState,
  model: Schema<"ModelResponse">,
): FitMode[] => [
  ...model.fit_modes.filter(({ id }) => id === state.selection.fitMode),
  ...model.fit_modes
    .filter(
      ({ id, disabled, quantities }) =>
        id !== state.selection.fitMode &&
        !disabled &&
        quantities.includes("seebeck") &&
        quantities.every((q) => state.data[q] !== undefined),
    )
    .sort((a, b) => b.quantities.length - a.quantities.length),
];

export const carriedValues = ({
  state,
  typed,
  mode,
  selectedMode,
}: {
  state: SessionState;
  typed: Set<string>;
  mode: FitMode;
  selectedMode: string | null;
}): Record<string, number> => {
  const names = new Set(mode.parameters.map(({ name }) => name));

  return Object.fromEntries(
    [...typed]
      .filter((name) => mode.id !== selectedMode && names.has(name))
      .flatMap((name) => {
        const value = state.parameters[selectedMode ?? ""]?.[name];

        return value === undefined ? [] : [[name, value]];
      }),
  );
};

/** What the user edited is held; with every fitted value held there is nothing to estimate. */
export const withEditsHeld = ({
  request,
  mode,
  scattering,
  edited,
}: {
  request: Schema<"FitApiRequest">;
  mode: FitMode;
  scattering: SessionState["selection"]["scattering"];
  edited: Set<string>;
}): Schema<"FitApiRequest"> | null => {
  const fitted = visibleParameters(mode, scattering)
    .filter(({ role }) => role === "fitted")
    .map(({ name }) => name);
  const held = [
    ...new Set([
      ...(request.held ?? []),
      ...fitted.filter((name) => edited.has(name)),
    ]),
  ].sort();

  if (fitted.every((name) => held.includes(name))) {
    return null;
  }
  const bounds = Object.fromEntries(
    Object.entries(request.bounds ?? {}).filter(
      ([name]) => !held.includes(name),
    ),
  );

  return {
    ...request,
    bounds,
    ...(held.length === 0 ? {} : { held }),
  };
};

export const sameSelection = (
  a: SessionState["selection"],
  b: SessionState["selection"],
): boolean =>
  a.scattering === b.scattering &&
  a.model === b.model &&
  a.bandConfiguration === b.bandConfiguration &&
  a.bands === b.bands &&
  a.parameterization === b.parameterization &&
  a.bandOffsetSlopeEvPerK === b.bandOffsetSlopeEvPerK &&
  a.carrierType === b.carrierType &&
  a.minTemperatureK === b.minTemperatureK &&
  a.maxTemperatureK === b.maxTemperatureK;

/** R_H that the mode does not fit still goes along, for the check of its sign against S. */
export const startBody = (
  request: Schema<"FitApiRequest">,
  hall: Schema<"MeasurementResponse"> | undefined,
): Schema<"StartRequest"> =>
  request.measurements.hall === undefined && hall !== undefined
    ? {
        ...request,
        hall_check: {
          temperature_k: [...hall.temperature_k],
          values: [...hall.values],
        },
      }
    : request;

export const signConflict = (
  answer: Schema<"StartResponse">,
): HallSignConflict | null => {
  if (!answer.hall_sign_conflict) {
    return null;
  }

  return answer.carrier_type === "n"
    ? "hall_positive_on_n"
    : "hall_negative_on_p";
};

/** A fixed value keeps its size and takes the sign of the estimate. */
export const signedLike = (
  value: number,
  previous: number | undefined,
): number => {
  const magnitude = previous === undefined ? undefined : Math.abs(previous);

  return magnitude === undefined ? value : Math.sign(value) * magnitude;
};
