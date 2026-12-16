import { isValidCarrierDensity } from "@/model/explicitDpb";
import {
  bandInputs,
  hasValidValleys,
  twoBandDegeneracy,
} from "@/model/composition";
import type { BandDiagramRequest, CalcRequest } from "@/api/client";
import { parameterValues } from "@/model/parameters";
import {
  fitModeOf,
  type FitModeDescription,
  type ModelDescription,
} from "@/model/selection";
import {
  fitData,
  type FitData,
  type Quantity,
  type SessionState,
} from "@/session/store";

function pointsInRange(
  data: FitData,
  minK: number,
  maxK: number,
): { temperature: number; value: number }[] {
  return data.temperature_k.flatMap((temperature, index) => {
    const value = data.values[index];
    return temperature >= minK && temperature <= maxK && value !== undefined
      ? [{ temperature, value }]
      : [];
  });
}

// The RMSE of every quantity is a percent of the data, which the API refuses at 0.
function usablePoints(data: FitData, minK: number, maxK: number) {
  return pointsInRange(data, minK, maxK).filter(({ value }) => value !== 0);
}

type RequestState = Pick<
  SessionState,
  "selection" | "parameters" | "data" | "interpolation"
>;

/** Where a chart's model curve starts when it shows the model beyond the fit range. */
export const WIDE_CURVE_MIN_K = 1;
/**
 * The most points of a curve drawn beyond the fit range: 50 points in a fit range of 100 K, from
 * 1 K to 800 K. Still fast enough to follow a slider: at 400 points SPB, explicit DPB and TPB
 * take 0.02 to 0.2 s, the most for κ of DPB.
 */
export const WIDE_CURVE_MAX_POINTS = 400;

export interface CurveSpan {
  /**
   * Draws the model from 1 K to the last measured temperature, to show how it behaves beyond the
   * fit range. The RMSE still compares only the points in the fit range.
   */
  wide?: boolean;
}

/** The highest measured temperature of the mode's quantities, as loaded, or null with no data. */
function lastMeasuredK(
  state: RequestState,
  quantities: readonly Quantity[],
): number | null {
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
}

/**
 * The curve's grid. A wide curve keeps at least the default number of points in the fit range,
 * up to `WIDE_CURVE_MAX_POINTS` in all.
 */
function curveGrid(
  state: RequestState,
  quantities: readonly Quantity[],
  defaultPoints: number,
  minK: number,
  maxK: number,
  span: CurveSpan,
): Pick<CalcRequest, "min_temperature_k" | "max_temperature_k" | "points"> {
  const lastK = span.wide === true ? lastMeasuredK(state, quantities) : null;
  if (lastK === null || minK >= maxK) {
    return { min_temperature_k: minK, max_temperature_k: maxK };
  }
  const fromK = Math.min(WIDE_CURVE_MIN_K, minK);
  const toK = Math.max(maxK, lastK);
  // A model whose default is above the cap keeps its default.
  const points = Math.max(
    defaultPoints,
    Math.min(
      WIDE_CURVE_MAX_POINTS,
      Math.ceil((defaultPoints * (toK - fromK)) / (maxK - minK)),
    ),
  );
  return { min_temperature_k: fromK, max_temperature_k: toK, points };
}

/**
 * The model curves to ask for, or null without a runnable mode and temperature range.
 * Measurements are optional and hold only points in the fit range, as the API asks.
 */
export function calcRequest(
  state: RequestState,
  models: readonly ModelDescription[] | undefined,
  span: CurveSpan = {},
): CalcRequest | null {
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

  const measurements: NonNullable<CalcRequest["measurements"]> = {};
  let extrapolated = false;
  for (const quantity of mode.quantities) {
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

  return {
    model: model.id,
    ...bandInputs(selection),
    fit_mode: mode.id,
    scattering: selection.scattering,
    parameters: parameterValues(mode, state.parameters[mode.id], selection),
    ...curveGrid(
      state,
      mode.quantities,
      model.default_curve_points,
      minK,
      maxK,
      span,
    ),
    ...twoBandDegeneracy(selection),
    extrapolated,
    measurements,
  };
}

/**
 * What a curve is of. An answer for other values of the same scope may stay while waiting, as it
 * only lags behind. One of another scope is a different curve, and must not pass for this one.
 */
export function requestScope(request: CalcRequest): string {
  return JSON.stringify([
    request.model,
    request.fit_mode,
    request.scattering,
    request.kind ?? "measured",
    ...Object.values(explicitDpbInputsFromRequest(request)),
  ]);
}

/** The sketch of the bands for the current values, which needs no data, or null with no mode. */
export function bandDiagramRequest(
  state: RequestState,
  models: readonly ModelDescription[] | undefined,
): BandDiagramRequest | null {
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
}

/** As `requestScope`: another mode has other bands, and must not pass for this one's. */
export function bandDiagramScope(request: BandDiagramRequest): string {
  return JSON.stringify([
    request.model,
    request.fit_mode,
    ...Object.values(explicitDpbInputsFromRequest(request)),
  ]);
}

/** Other curves of the same values. These take no measurements, and need no data. */
export function derivedRequest(
  state: RequestState,
  models: readonly ModelDescription[] | undefined,
  kind: NonNullable<CalcRequest["kind"]>,
  span: CurveSpan = {},
): CalcRequest | null {
  const request = calcRequest(state, models, span);
  return (
    request && {
      ...request,
      kind,
      measurements: {},
      extrapolated: false,
    }
  );
}

/** The absolute mass of band 1 that only R_H sets in DPB. */
const HALL_MASS = "m1";

/**
 * The model's mode that also fits R_H, for a mode that does not: the one whose quantities hold the
 * current mode's and R_H, that takes the chosen scattering. Undefined if there is none.
 */
export function hallModeOf(
  model: ModelDescription | undefined,
  mode: FitModeDescription | undefined,
  scattering: string | null,
): FitModeDescription | undefined {
  if (model === undefined || mode === undefined) return undefined;
  if (mode.quantities.includes("hall")) return undefined;
  return model.fit_modes.find(
    (candidate) =>
      candidate.quantities.includes("hall") &&
      mode.quantities.every((quantity) =>
        candidate.quantities.includes(quantity),
      ) &&
      !candidate.disabled &&
      (scattering === null || candidate.scattering.includes(scattering)),
  );
}

/**
 * R_H of the current values in a mode that does not fit it, as the mode that also fits R_H
 * computes it. Every value the current mode has is the one it shows. Of the others, m₁ is the
 * one the R_H mode holds, or its default. The rest keep what the R_H mode holds after S + ρ, and
 * their defaults after S alone: S alone assumes equal scattering factors (B = 1), which the
 * defaults give. It takes no measurements, so it has no RMSE: nothing fits it. Null where the
 * mode fits R_H itself, or no mode of the model does.
 */
export function hallFromParametersRequest(
  state: RequestState,
  models: readonly ModelDescription[] | undefined,
  span: CurveSpan = {},
): CalcRequest | null {
  const { selection } = state;
  const model = models?.find(({ id }) => id === selection.model);
  const mode = fitModeOf(model, selection.fitMode);
  const hallMode = hallModeOf(model, mode, selection.scattering);
  if (mode === undefined || hallMode === undefined) return null;
  const current = parameterValues(mode, state.parameters[mode.id], selection);
  const held = state.parameters[hallMode.id] ?? {};
  const seebeckOnly = mode.quantities.length === 1;
  const values: Record<string, number> = {};
  for (const [name, value] of Object.entries(held)) {
    if (name === HALL_MASS || !seebeckOnly) values[name] = value;
  }
  const request = calcRequest(
    {
      ...state,
      selection: { ...selection, fitMode: hallMode.id },
      parameters: {
        ...state.parameters,
        [hallMode.id]: { ...values, ...current },
      },
    },
    models,
    span,
  );
  return (
    request && {
      ...request,
      measurements: {},
      extrapolated: false,
    }
  );
}

export interface RmseGaps {
  /** Whether any data of this fit mode are loaded. */
  hasData: boolean;
  /** Data are loaded, and no point lies in the fit range. */
  noPointsInRange: Quantity[];
  /** The switch is on, and these have no usable interpolated values. */
  notInterpolated: Quantity[];
  /** Points with a value of 0 were left out of the RMSE. */
  zerosLeftOut: Quantity[];
}

/** Why an RMSE is missing or leaves points out, though data are loaded. */
export function rmseGaps(
  state: RequestState,
  models: readonly ModelDescription[] | undefined,
): RmseGaps {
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
    const data = fitData(state, quantity);
    if (data === null) {
      if (!state.interpolation.loading) {
        gaps.notInterpolated.push(quantity);
      }
      continue;
    }
    const inRange = pointsInRange(data, minK, maxK);
    if (inRange.length === 0) {
      gaps.noPointsInRange.push(quantity);
    } else if (usablePoints(data, minK, maxK).length < inRange.length) {
      gaps.zerosLeftOut.push(quantity);
    }
  }
  return gaps;
}

function explicitDpbInputsFromRequest(
  request: CalcRequest | BandDiagramRequest,
) {
  if (request.parameterization === "explicit_fermi_v1")
    return {
      parameterization: request.parameterization,
      band_configuration: request.band_configuration,
      ...(request.carrier_type == null
        ? {}
        : { carrier_type: request.carrier_type }),
      band_1_degeneracy: request.band_1_degeneracy,
      band_2_degeneracy: request.band_2_degeneracy,
    };
  if (request.parameterization === "band_composition_v1")
    return {
      parameterization: request.parameterization,
      bands: JSON.stringify(request.bands ?? []),
    };
  if (request.parameterization !== "explicit_density_v1") return {};
  return {
    parameterization: request.parameterization,
    band_configuration: request.band_configuration,
    net_electron_density_per_m3: request.net_electron_density_per_m3,
    band_1_degeneracy: request.band_1_degeneracy,
    band_2_degeneracy: request.band_2_degeneracy,
  };
}
