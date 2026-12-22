import {
  bandInputs,
  fitModeOf,
  hasValidValleys,
  isValidCarrierDensity,
  parameterValues,
  twoBandDegeneracy,
} from "@entities/fit-model/@x/session";
import type { Quantity, Schema } from "@shared/api";

import { type FitData, fitData, type SessionState } from "../model/store";

const pointsInRange = (
  data: FitData,
  minK: number,
  maxK: number,
): { temperature: number; value: number }[] =>
  data.temperature_k.flatMap((temperature, index) => {
    const value = data.values[index];

    return temperature >= minK && temperature <= maxK && value !== undefined
      ? [{ temperature, value }]
      : [];
  });

// The RMSE of every quantity is a percent of the data, which the API refuses at 0.
const usablePoints = (data: FitData, minK: number, maxK: number) =>
  pointsInRange(data, minK, maxK).filter(({ value }) => value !== 0);

type RequestState = Pick<
  SessionState,
  "selection" | "parameters" | "data" | "interpolation"
>;

const WIDE_CURVE_MIN_K = 1;
/** SPB, explicit DPB and TPB take 0.02–0.2 s at 400 points, fast enough to follow a slider. */
const WIDE_CURVE_MAX_POINTS = 400;

export interface CurveSpan {
  /** The RMSE still compares only the points in the fit range. */
  wide?: boolean;
}

const lastMeasuredK = (
  state: RequestState,
  quantities: readonly Quantity[],
): number | null => {
  let last: number | null = null;
  for (const quantity of quantities) {
    for (const temperatureK of state.data[quantity]?.measurement
      .temperature_k ?? []) {
      if (
        Number.isFinite(temperatureK) &&
        (last === null || temperatureK > last)
      ) {
        last = temperatureK;
      }
    }
  }

  return last;
};

const curveGrid = (
  state: RequestState,
  {
    quantities,
    defaultPoints,
    minK,
    maxK,
    span,
  }: {
    quantities: readonly Quantity[];
    defaultPoints: number;
    minK: number;
    maxK: number;
    span: CurveSpan;
  },
): Pick<
  Schema<"CalcRequest">,
  "min_temperature_k" | "max_temperature_k" | "points"
> => {
  const lastK = span.wide === true ? lastMeasuredK(state, quantities) : null;

  if (lastK === null || minK >= maxK) {
    return { min_temperature_k: minK, max_temperature_k: maxK };
  }
  const fromK = Math.min(WIDE_CURVE_MIN_K, minK);
  const toK = Math.max(maxK, lastK);
  const points = Math.max(
    defaultPoints,
    Math.min(
      WIDE_CURVE_MAX_POINTS,
      Math.ceil((defaultPoints * (toK - fromK)) / (maxK - minK)),
    ),
  );

  return { min_temperature_k: fromK, max_temperature_k: toK, points };
};

const calcSetup = (
  state: RequestState,
  models: readonly Schema<"ModelResponse">[] | undefined,
) => {
  const { selection } = state;
  const model = models?.find(({ id }) => id === selection.model);
  const mode = fitModeOf(model, selection.fitMode);
  const minK = selection.minTemperatureK;
  const maxK = selection.maxTemperatureK;

  if (
    model === undefined ||
    mode === undefined ||
    mode.disabled ||
    !isValidCarrierDensity(selection) ||
    !hasValidValleys(selection) ||
    minK === null ||
    maxK === null
  ) {
    return null;
  }

  return { model, mode, minK, maxK };
};

const calcMeasurements = (
  state: RequestState,
  quantities: readonly Quantity[],
  minK: number,
  maxK: number,
): Pick<Schema<"CalcRequest">, "extrapolated" | "measurements"> => {
  const measurements: NonNullable<Schema<"CalcRequest">["measurements"]> = {};
  let extrapolated = false;
  for (const quantity of quantities) {
    const data = fitData(state, quantity);
    const points = data === null ? [] : usablePoints(data, minK, maxK);

    if (data !== null && points.length > 0) {
      measurements[quantity] = {
        temperature_k: points.map(({ temperature }) => temperature),
        values: points.map(({ value }) => value),
      };
      extrapolated ||= data.extrapolated;
    }
  }

  return { extrapolated, measurements };
};

export const calcRequest = (
  state: RequestState,
  models: readonly Schema<"ModelResponse">[] | undefined,
  span: CurveSpan = {},
): Schema<"CalcRequest"> | null => {
  const setup = calcSetup(state, models);

  if (setup === null) {
    return null;
  }
  const { selection } = state;
  const { model, mode, minK, maxK } = setup;

  return {
    model: model.id,
    ...bandInputs(selection),
    fit_mode: mode.id,
    scattering: selection.scattering,
    parameters: parameterValues(mode, state.parameters[mode.id], selection),
    ...curveGrid(state, {
      quantities: mode.quantities,
      defaultPoints: model.default_curve_points,
      minK,
      maxK,
      span,
    }),
    ...twoBandDegeneracy(selection),
    ...calcMeasurements(state, mode.quantities, minK, maxK),
  };
};

/** Another scope's answer must not pass for this curve; one of the same scope only lags behind. */
export const requestScope = (request: Schema<"CalcRequest">): string =>
  JSON.stringify([
    request.model,
    request.fit_mode,
    request.scattering,
    request.kind ?? "measured",
    ...Object.values(explicitDpbInputsFromRequest(request)),
  ]);

export const bandDiagramRequest = (
  state: RequestState,
  models: readonly Schema<"ModelResponse">[] | undefined,
): Schema<"BandDiagramRequest"> | null => {
  const { selection } = state;
  const model = models?.find(({ id }) => id === selection.model);
  const mode = fitModeOf(model, selection.fitMode);

  return model === undefined ||
    mode === undefined ||
    mode.disabled ||
    !isValidCarrierDensity(selection) ||
    !hasValidValleys(selection)
    ? null
    : {
        model: model.id,
        ...bandInputs(selection),
        fit_mode: mode.id,
        parameters: parameterValues(mode, state.parameters[mode.id], selection),
        ...twoBandDegeneracy(selection),
      };
};

export const bandDiagramScope = (
  request: Schema<"BandDiagramRequest">,
): string =>
  JSON.stringify([
    request.model,
    request.fit_mode,
    ...Object.values(explicitDpbInputsFromRequest(request)),
  ]);

const CALC_ONLY = [
  "min_temperature_k",
  "max_temperature_k",
  "points",
  "extrapolated",
  "kind",
  "rmse_points",
] as const;
type CalcOnlyKey = (typeof CALC_ONLY)[number];
const CALC_ONLY_KEYS: ReadonlySet<string> = new Set(CALC_ONLY);

export const dopingSweepRequest = (
  state: RequestState,
  models: readonly Schema<"ModelResponse">[] | undefined,
  temperatureK: number,
): Schema<"DopingSweepRequest"> | null => {
  const request = calcRequest(state, models);

  if (request === null) {
    return null;
  }
  const measurements: NonNullable<
    Schema<"DopingSweepRequest">["measurements"]
  > = {};
  for (const quantity of ["seebeck", "resistivity", "hall"] as const) {
    const data = fitData(state, quantity);
    const points = data === null ? [] : usablePoints(data, 0, Infinity);

    if (points.length > 0) {
      measurements[quantity] = {
        temperature_k: points.map(({ temperature }) => temperature),
        values: points.map(({ value }) => value),
      };
    }
  }
  const model = Object.fromEntries(
    Object.entries(request).filter(([key]) => !CALC_ONLY_KEYS.has(key)),
  ) as Omit<typeof request, CalcOnlyKey>;

  return { ...model, temperature_k: temperatureK, measurements };
};

export const dopingSweepScope = (
  request: Schema<"DopingSweepRequest">,
): string =>
  JSON.stringify([
    request.model,
    request.fit_mode,
    request.scattering,
    "doping_sweep",
    request.temperature_k,
    ...Object.values(explicitDpbInputsFromRequest(request)),
  ]);

export const derivedRequest = (
  state: RequestState,
  models: readonly Schema<"ModelResponse">[] | undefined,
  kind: NonNullable<Schema<"CalcRequest">["kind"]>,
  span: CurveSpan = {},
): Schema<"CalcRequest"> | null => {
  const request = calcRequest(state, models, span);

  return (
    request && {
      ...request,
      kind,
      measurements: {},
      extrapolated: false,
    }
  );
};

type CurveKind = Schema<"CalcBatchRequest">["kinds"][number];

/** The inputs every kind of a batch shares: a request without its kind or kinds. */
const withoutKinds = (
  request: Schema<"CalcRequest"> | Schema<"CalcBatchRequest">,
): Omit<Schema<"CalcRequest">, "kind"> =>
  Object.fromEntries(
    Object.entries(request).filter(
      ([key]) => key !== "kind" && key !== "kinds",
    ),
  ) as Omit<Schema<"CalcRequest">, "kind">;

/**
 * Several derived curves of the same values in one request, which the API counts as one
 * calculation and answers kind by kind as it would `derivedRequest` for each.
 */
export const derivedBatchRequest = (
  state: RequestState,
  models: readonly Schema<"ModelResponse">[] | undefined,
  kinds: readonly CurveKind[],
  span: CurveSpan = {},
): Schema<"CalcBatchRequest"> | null => {
  const [first] = kinds;

  if (first === undefined) {
    return null;
  }
  const request = derivedRequest(state, models, first, span);

  return request && { ...withoutKinds(request), kinds: [...kinds] };
};

/** What `POST /api/calc` would be asked for one kind of a batch. */
export const kindRequest = (
  batch: Schema<"CalcBatchRequest">,
  kind: CurveKind,
): Schema<"CalcRequest"> => ({ ...withoutKinds(batch), kind });

export interface RmseGaps {
  hasData: boolean;
  noPointsInRange: Quantity[];
  notInterpolated: Quantity[];
  zerosLeftOut: Quantity[];
}

const rmseGapOf = (
  state: RequestState,
  quantity: Quantity,
  minK: number,
  maxK: number,
): "noPointsInRange" | "notInterpolated" | "zerosLeftOut" | null => {
  const data = fitData(state, quantity);

  if (data === null) {
    return state.interpolation.loading ? null : "notInterpolated";
  }
  const inRange = pointsInRange(data, minK, maxK);

  if (inRange.length === 0) {
    return "noPointsInRange";
  }

  return usablePoints(data, minK, maxK).length < inRange.length
    ? "zerosLeftOut"
    : null;
};

export const rmseGaps = (
  state: RequestState,
  models: readonly Schema<"ModelResponse">[] | undefined,
): RmseGaps => {
  const gaps: RmseGaps = {
    hasData: false,
    noPointsInRange: [],
    notInterpolated: [],
    zerosLeftOut: [],
  };
  const { selection } = state;
  const model = models?.find(({ id }) => id === selection.model);
  const mode = fitModeOf(model, selection.fitMode);
  const minK = selection.minTemperatureK;
  const maxK = selection.maxTemperatureK;

  if (mode === undefined || minK === null || maxK === null) {
    return gaps;
  }
  for (const quantity of mode.quantities) {
    if (state.data[quantity] === undefined) {
      continue;
    }
    gaps.hasData = true;
    const gap = rmseGapOf(state, quantity, minK, maxK);

    if (gap !== null) {
      gaps[gap].push(quantity);
    }
  }

  return gaps;
};

const explicitDpbInputsFromRequest = (
  request:
    | Schema<"CalcRequest">
    | Schema<"BandDiagramRequest">
    | Schema<"DopingSweepRequest">,
) => {
  if (
    request.parameterization === "explicit_fermi_v1" ||
    request.parameterization === "explicit_potential_v1"
  ) {
    return {
      parameterization: request.parameterization,
      band_configuration: request.band_configuration,
      ...(request.carrier_type == null
        ? {}
        : { carrier_type: request.carrier_type }),
      ...(request.band_offset_slope_ev_per_k === undefined
        ? {}
        : { band_offset_slope_ev_per_k: request.band_offset_slope_ev_per_k }),
      band_1_degeneracy: request.band_1_degeneracy,
      band_2_degeneracy: request.band_2_degeneracy,
    };
  }

  if (request.parameterization === "band_composition_v1") {
    return {
      parameterization: request.parameterization,
      bands: JSON.stringify(request.bands ?? []),
    };
  }

  if (request.parameterization !== "explicit_density_v1") {
    return {};
  }

  return {
    parameterization: request.parameterization,
    band_configuration: request.band_configuration,
    net_electron_density_per_m3: request.net_electron_density_per_m3,
    band_1_degeneracy: request.band_1_degeneracy,
    band_2_degeneracy: request.band_2_degeneracy,
  };
};
