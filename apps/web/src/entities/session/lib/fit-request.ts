import {
  bandInputs,
  fillsByLevel,
  fitModeOf,
  hasValidValleys,
  heldForFit,
  heldOf,
  isComposition,
  isExplicitDpb,
  isValidCarrierDensity,
  KANE_PARABOLIC_MODEL,
  parameterValues,
  type Selection,
  THREE_BAND_MODEL,
  visibleParameters,
} from "@entities/fit-model/@x/session";
import { hasOpenUnitDoubt } from "@entities/measurement/@x/session";
import type { Quantity, Schema } from "@shared/api";

import { fitData, type FitState, type SessionState } from "../model/store";
import { fitAssumptions } from "./fit-assumptions";

type FitInputs = Pick<
  SessionState,
  | "selection"
  | "parameters"
  | "data"
  | "interpolation"
  | "customBounds"
  | "held"
>;

export type FitBlocker =
  | { reason: "no_mode" }
  | { reason: "missing_data"; quantities: Quantity[] }
  | { reason: "unit_in_doubt"; quantities: Quantity[] }
  | { reason: "interpolating" }
  | { reason: "not_interpolated"; quantities: Quantity[] }
  | { reason: "no_points_in_range"; quantities: Quantity[] }
  | { reason: "all_held" }
  | { reason: "invalid_density" }
  | { reason: "invalid_valleys" }
  | { reason: "start_outside_bounds"; parameters: string[] };

type InputBlocker = Exclude<FitBlocker, { reason: "start_outside_bounds" }>;

/** Legacy DPB (m_eff, band gap) stays on the verified method, which the engine refuses. */
export const fitAlgorithm = (
  selection: Pick<Selection, "model" | "parameterization">,
): "fit-engine-v1" | "verified-sequential-v2" =>
  isComposition(selection) ||
  selection.model === "spb" ||
  selection.model === "skb" ||
  isExplicitDpb(selection)
    ? "fit-engine-v1"
    : "verified-sequential-v2";

/** The shared engine refines several starts and has no iteration count or limit. */
export const countsIterations = (
  fit: FitState,
  selection: Pick<Selection, "model" | "parameterization">,
): boolean => {
  const algorithm =
    fit.status === "done" ? fit.result.algorithm : fitAlgorithm(selection);

  return algorithm !== "fit-engine-v1";
};

type FitRequestBody = Schema<"FitApiRequest">;
interface Blocked {
  blocked: InputBlocker;
}

interface FitSetup {
  model: Schema<"ModelResponse">;
  mode: Schema<"FitModeResponse">;
  range: { minK: number; maxK: number };
}

const fitSetup = (
  state: FitInputs,
  models: readonly Schema<"ModelResponse">[] | undefined,
): FitSetup | Blocked => {
  const { selection } = state;
  const model = models?.find(({ id }) => id === selection.model);
  const mode = fitModeOf(model, selection.fitMode);
  const minK = selection.minTemperatureK;
  const maxK = selection.maxTemperatureK;

  if (
    model === undefined ||
    mode === undefined ||
    mode.disabled ||
    minK === null ||
    maxK === null
  ) {
    return { blocked: { reason: "no_mode" } };
  }

  if (!isValidCarrierDensity(selection)) {
    return { blocked: { reason: "invalid_density" } };
  }

  if (!hasValidValleys(selection)) {
    return { blocked: { reason: "invalid_valleys" } };
  }

  return { model, mode, range: { minK, maxK } };
};

const dataBlocker = (
  state: FitInputs,
  quantities: readonly Quantity[],
): InputBlocker | null => {
  const missing = quantities.filter((q) => state.data[q] === undefined);

  if (missing.length > 0) {
    return { reason: "missing_data", quantities: missing };
  }
  // A wrong unit makes a fit wrong by a factor, so data in doubt wait for a fix or a confirmation.
  const doubted = quantities.filter((q) => hasOpenUnitDoubt(state.data[q]));

  if (doubted.length > 0) {
    return { reason: "unit_in_doubt", quantities: doubted };
  }

  return state.interpolation.enabled && state.interpolation.loading
    ? { reason: "interpolating" }
    : null;
};

interface FitMeasurements {
  measurements: FitRequestBody["measurements"];
  measuredPoints: Partial<Record<Quantity, number>>;
  extrapolated: boolean;
}

const measuredInRange = (
  state: FitInputs,
  quantity: Quantity,
  { minK, maxK }: FitSetup["range"],
): number | undefined =>
  state.data[quantity]?.measurement.temperature_k.filter(
    (t) => t >= minK && t <= maxK,
  ).length;

const fitMeasurements = (
  state: FitInputs,
  quantities: readonly Quantity[],
  range: FitSetup["range"],
): FitMeasurements | Blocked => {
  const { minK, maxK } = range;
  const measurements: FitRequestBody["measurements"] = {};
  // Interpolated points are not independent measurements: both fit methods count each quantity
  // as its measured points in the range.
  const measuredPoints: Partial<Record<Quantity, number>> = {};
  const notInterpolated: Quantity[] = [];
  const noPoints: Quantity[] = [];
  let extrapolated = false;
  for (const quantity of quantities) {
    const data = fitData(state, quantity);

    if (data === null) {
      notInterpolated.push(quantity);
    } else if (!data.temperature_k.some((t) => t >= minK && t <= maxK)) {
      noPoints.push(quantity);
    } else {
      measurements[quantity] = {
        temperature_k: [...data.temperature_k],
        values: [...data.values],
      };
      extrapolated ||= data.extrapolated;
      const measured = measuredInRange(state, quantity, range);

      if (state.interpolation.enabled && measured !== undefined) {
        // Interpolation can fill a range with no measured point; count it as one.
        measuredPoints[quantity] = Math.max(1, measured);
      }
    }
  }

  if (notInterpolated.length > 0) {
    return {
      blocked: { reason: "not_interpolated", quantities: notInterpolated },
    };
  }

  if (noPoints.length > 0) {
    return { blocked: { reason: "no_points_in_range", quantities: noPoints } };
  }

  return { measurements, measuredPoints, extrapolated };
};

const fitHeld = (
  state: FitInputs,
  mode: Schema<"FitModeResponse">,
): { fitted: string[]; held: string[] } => {
  const { selection } = state;
  // Held parameters of another scattering type are not fitted, so the request leaves them out.
  const fitted = visibleParameters(mode, selection.scattering)
    .filter(({ role }) => role === "fitted")
    .map(({ name }) => name);
  // Sorted, so that the order of the clicks does not make another request.
  const held = heldForFit(selection, heldOf(state.held, mode))
    .filter((name) => fitted.includes(name))
    .sort();

  return { fitted, held };
};

// Every bound the fit rests on goes with it, the description's too, so the request and the record
// of the fit say what it assumed, and no server default stands in unseen.
const fitBounds = (
  state: FitInputs,
  assumptions: ReturnType<typeof fitAssumptions>,
  held: readonly string[],
) =>
  Object.fromEntries(
    assumptions.bounds
      .filter(
        ({ parameter }) =>
          !(isExplicitDpb(state.selection) && held.includes(parameter.name)),
      )
      .map(
        ({ parameter, bounds: chosen }) => [parameter.name, chosen] as const,
      ),
  );

const requestBody = (
  state: FitInputs,
  { model, mode, range }: FitSetup,
  { measurements, measuredPoints, extrapolated }: FitMeasurements,
  held: string[],
): FitRequestBody => {
  const { selection } = state;
  const assumptions = fitAssumptions(state, mode);
  const bounds = fitBounds(state, assumptions, held);

  return {
    algorithm: fitAlgorithm(selection),
    model: model.id,
    ...bandInputs(selection),
    fit_mode: mode.id,
    scattering: selection.scattering,
    start: parameterValues(mode, state.parameters[mode.id], selection),
    ...(Object.keys(bounds).length === 0 ? {} : { bounds }),
    ...(held.length === 0 ? {} : { held }),
    min_temperature_k: range.minK,
    max_temperature_k: range.maxK,
    ...(assumptions.degeneracy === null
      ? {}
      : {
          band_1_degeneracy: assumptions.degeneracy.band1,
          band_2_degeneracy: assumptions.degeneracy.band2,
        }),
    extrapolated,
    measurements,
    ...(Object.keys(measuredPoints).length > 0
      ? { measured_points: measuredPoints }
      : {}),
    // As desktop SeeBand: S alone sets the bands, the other quantities the scattering.
    ...(bandsFromSeebeck(selection, mode.id)
      ? { band_parameters_from: bandParametersFrom(selection) }
      : {}),
  };
};

export const fitRequest = (
  state: FitInputs,
  models: readonly Schema<"ModelResponse">[] | undefined,
): { request: FitRequestBody } | Blocked => {
  const setup = fitSetup(state, models);

  if ("blocked" in setup) {
    return setup;
  }
  const blocker = dataBlocker(state, setup.mode.quantities);

  if (blocker !== null) {
    return { blocked: blocker };
  }
  const measured = fitMeasurements(state, setup.mode.quantities, setup.range);

  if ("blocked" in measured) {
    return measured;
  }
  const { fitted, held } = fitHeld(state, setup.mode);

  if (fitted.length > 0 && held.length === fitted.length) {
    return { blocked: { reason: "all_held" } };
  }

  return { request: requestBody(state, setup, measured, held) };
};

/**
 * Explicit DPB chooses band 2, TPB bands 2 and 3 one at a time, and KPB the band beside the one of
 * the majority carrier type, on grids of offsets and mass ratios, by the χ² of S (and R_H); every
 * other model takes its band parameters from S alone.
 */
export const bandParametersFrom = (
  selection: Pick<Selection, "model" | "parameterization">,
): "nested" | "seebeck" =>
  (selection.model === "dpb" && fillsByLevel(selection.parameterization)) ||
  selection.model === THREE_BAND_MODEL ||
  selection.model === KANE_PARABOLIC_MODEL
    ? "nested"
    : "seebeck";

/** As desktop SeeBand: engine fits of S with ρ (and R_H) take band parameters from S alone. */
export const bandsFromSeebeck = (
  selection: Pick<Selection, "model" | "parameterization">,
  modeId: string,
): boolean =>
  fitAlgorithm(selection) === "fit-engine-v1" && /_s_rho(_rh)?$/.test(modeId);

/**
 * Separate from the request, as a fit moves values: with N2/N1 ≠ 1 they can read past the bounds
 * (D12), which must not look like a change of what is fitted. A start outside the description's
 * bounds is the API's to report, except with explicit bands and for μ, which a session converted
 * from E_F can have past them.
 */
export const startsOutsideBounds = (
  request: Schema<"FitApiRequest">,
  custom: Readonly<Record<string, Schema<"BoundsInput">>> = {},
): string[] => {
  const explicit = request.band_configuration != null;
  // Of three bands a held μ has no bounds to keep.
  const levelBounded = !(
    request.bands != null && request.held?.includes("mu_300_k")
  );

  return Object.entries(request.bounds ?? {}).flatMap(
    ([name, { lower, upper }]) => {
      const value = request.start[name];

      return (explicit ||
        (name === "mu_300_k" && levelBounded) ||
        name in custom) &&
        value !== undefined &&
        (value < lower || value > upper)
        ? [name]
        : [];
    },
  );
};

/** Without start values, which the fit itself moves; any other change makes it another fit. */
export const fitInputsKey = (request: Schema<"FitApiRequest">): string =>
  JSON.stringify({ ...request, start: undefined });

/**
 * As an older client meant it: an omitted bound was the description's, and so were N1 = N2 = 1, so
 * that an older session file compares with a request of now.
 */
export const withAssumptionsSpelledOut = (
  request: Schema<"FitApiRequest">,
  mode: Schema<"FitModeResponse">,
): Schema<"FitApiRequest"> => {
  const bounds = { ...request.bounds };
  const held = request.held ?? [];
  for (const parameter of visibleParameters(mode, request.scattering ?? null)) {
    const defaults = parameter.fit_bounds;

    if (
      parameter.role === "fitted" &&
      defaults != null &&
      bounds[parameter.name] === undefined &&
      !(request.band_configuration != null && held.includes(parameter.name))
    ) {
      bounds[parameter.name] = { lower: defaults.lower, upper: defaults.upper };
    }
  }
  const spelled: Schema<"FitApiRequest"> = { ...request, bounds };

  if (mode.degeneracy == null) {
    delete spelled.band_1_degeneracy;
    delete spelled.band_2_degeneracy;
  }

  return spelled;
};
