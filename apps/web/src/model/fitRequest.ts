import {
  bandInputs,
  hasValidValleys,
  isComposition,
  KANE_PARABOLIC_MODEL,
  THREE_BAND_MODEL,
} from "@/model/composition";
import {
  heldForFit,
  isExplicitDpb,
  isValidCarrierDensity,
} from "@/model/explicitDpb";
import type { FitRequest } from "@/api/client";
import { fitAssumptions } from "@/model/fitAssumptions";
import {
  parameterValues,
  visibleParameters,
  type FitBounds,
} from "@/model/parameters";
import {
  fitModeOf,
  type FitModeDescription,
  type ModelDescription,
  heldOf,
} from "@/model/selection";
import {
  fitData,
  hasOpenUnitDoubt,
  type FitState,
  type Quantity,
  type Selection,
  type SessionState,
} from "@/session/store";

type FitInputs = Pick<
  SessionState,
  | "selection"
  | "parameters"
  | "data"
  | "interpolation"
  | "customBounds"
  | "held"
>;

/** Why a fit cannot start, for a text that names the quantities. */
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

/** Blockers that come from the request as it is, and so before it is built. */
type InputBlocker = Exclude<FitBlocker, { reason: "start_outside_bounds" }>;

/**
 * The method the app asks for. Three bands, Kane + parabolic, SPB, SKB and explicit DPB fit by the shared engine. DPB in
 * the legacy parameters (m_eff, band gap) stays on the verified method, which the engine refuses.
 */
export function fitAlgorithm(
  selection: Pick<Selection, "model" | "parameterization">,
): "fit-engine-v1" | "verified-sequential-v2" {
  return isComposition(selection) ||
    selection.model === "spb" ||
    selection.model === "skb" ||
    isExplicitDpb(selection)
    ? "fit-engine-v1"
    : "verified-sequential-v2";
}

/**
 * Whether the fit on screen counts iterations. The shared engine refines several starts and has
 * no iteration count or limit, so only a fit by another method shows them.
 */
export function countsIterations(
  fit: FitState,
  selection: Pick<Selection, "model" | "parameterization">,
): boolean {
  const algorithm =
    fit.status === "done" ? fit.result.algorithm : fitAlgorithm(selection);
  return algorithm !== "fit-engine-v1";
}

/** A request for the current values, or why there can be none. */
export function fitRequest(
  state: FitInputs,
  models: readonly ModelDescription[] | undefined,
): { request: FitRequest } | { blocked: InputBlocker } {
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

  if (!isValidCarrierDensity(selection))
    return { blocked: { reason: "invalid_density" } };
  if (!hasValidValleys(selection))
    return { blocked: { reason: "invalid_valleys" } };
  const quantities = mode.quantities;
  const missing = quantities.filter((q) => state.data[q] === undefined);
  if (missing.length > 0) {
    return { blocked: { reason: "missing_data", quantities: missing } };
  }
  // A wrong unit makes a fit wrong by a factor, so data in doubt wait for a fix or a confirmation.
  const doubted = quantities.filter((q) => hasOpenUnitDoubt(state.data[q]));
  if (doubted.length > 0) {
    return { blocked: { reason: "unit_in_doubt", quantities: doubted } };
  }
  if (state.interpolation.enabled && state.interpolation.loading) {
    return { blocked: { reason: "interpolating" } };
  }

  const measurements: FitRequest["measurements"] = {};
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
      // The API takes only the points in the range into the fit.
      measurements[quantity] = {
        temperature_k: [...data.temperature_k],
        values: [...data.values],
      };
      extrapolated ||= data.extrapolated;
      const measured = state.data[quantity]?.measurement.temperature_k.filter(
        (t) => t >= minK && t <= maxK,
      ).length;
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

  // Held parameters of another scattering type are not fitted, so the request leaves them out.
  const fitted = visibleParameters(mode, selection.scattering)
    .filter(({ role }) => role === "fitted")
    .map(({ name }) => name);
  // Sorted, so that the order of the clicks does not make another request.
  const held = heldForFit(selection, heldOf(state.held, mode))
    .filter((name) => fitted.includes(name))
    .sort();
  if (fitted.length > 0 && held.length === fitted.length) {
    return { blocked: { reason: "all_held" } };
  }

  // Every bound the fit rests on goes with it, the description's too, so the request and the
  // record of the fit say what it assumed, and no server default stands in unseen (#260).
  const assumptions = fitAssumptions(state, mode);
  const bounds = Object.fromEntries(
    assumptions.bounds
      .filter(
        ({ parameter }) =>
          !(isExplicitDpb(selection) && held.includes(parameter.name)),
      )
      .map(
        ({ parameter, bounds: chosen }) => [parameter.name, chosen] as const,
      ),
  );

  const algorithm = fitAlgorithm(selection);
  return {
    request: {
      algorithm,
      model: model.id,
      ...bandInputs(selection),
      fit_mode: mode.id,
      scattering: selection.scattering,
      start: parameterValues(mode, state.parameters[mode.id], selection),
      ...(Object.keys(bounds).length === 0 ? {} : { bounds }),
      ...(held.length === 0 ? {} : { held }),
      min_temperature_k: minK,
      max_temperature_k: maxK,
      // Only a mode with valley multiplicities takes them.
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
    },
  };
}

/**
 * Explicit DPB chooses band 2, TPB bands 2 and 3 one at a time, and KPB the band beside the one
 * of the majority carrier type, on grids of offsets and mass ratios, by the χ² of S (and
 * R_H); every other model takes its band parameters from S alone (project owner, 2026-12-16).
 */
export function bandParametersFrom(
  selection: Pick<Selection, "model" | "parameterization">,
): "nested" | "seebeck" {
  return (selection.model === "dpb" &&
    selection.parameterization === "explicit_fermi_v1") ||
    selection.model === THREE_BAND_MODEL ||
    selection.model === KANE_PARABOLIC_MODEL
    ? "nested"
    : "seebeck";
}

/**
 * Fits of S with ρ (and R_H) on the shared engine take their band parameters from S alone, as
 * desktop SeeBand does: every model but legacy DPB, which fits on the verified method.
 */
export function bandsFromSeebeck(
  selection: Pick<Selection, "model" | "parameterization">,
  modeId: string,
): boolean {
  return (
    fitAlgorithm(selection) === "fit-engine-v1" && /_s_rho(_rh)?$/.test(modeId)
  );
}

/**
 * What a request starts outside the bounds the user set. It is separate from the request because it
 * is about values, which a fit moves as it runs: with N2/N1 other than 1 they can read past the
 * bounds (D12), and that must not look like a change of what is being fitted. A request holds the
 * description's bounds too (#260), and a start outside those is for the API to report, except with
 * explicit bands, whose bounds are all the user's to choose.
 */
export function startsOutsideBounds(
  request: FitRequest,
  custom: Readonly<Record<string, FitBounds>> = {},
): string[] {
  const explicit = request.band_configuration != null;
  return Object.entries(request.bounds ?? {}).flatMap(
    ([name, { lower, upper }]) => {
      const value = request.start[name];
      return (explicit || name in custom) &&
        value !== undefined &&
        (value < lower || value > upper)
        ? [name]
        : [];
    },
  );
}

/**
 * What a running fit depends on. Its start values are not part of this, as the fit itself moves
 * them, and a change to anything else makes it a fit of something no longer on screen.
 */
export function fitInputsKey(request: FitRequest): string {
  return JSON.stringify({ ...request, start: undefined });
}

/**
 * A request as a client from before #260 meant it: a bound it left out was the description's, and
 * so were N1 = N2 = 1, which it sent for a mode without valley multiplicities too. This lets a
 * session file of that time compare with a request of now.
 */
export function withAssumptionsSpelledOut(
  request: FitRequest,
  mode: FitModeDescription,
): FitRequest {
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
  const spelled: FitRequest = { ...request, bounds };
  if (mode.degeneracy == null) {
    delete spelled.band_1_degeneracy;
    delete spelled.band_2_degeneracy;
  }
  return spelled;
}
