import type { ApiErrorDetail } from "@shared/api";

import { FIT_MODEL_STRINGS } from "../config/strings";
import type { Selection } from "./selection-state";

/** What new explicit DPB uses. The other two stay for the sessions saved with them. */
export const NEW_DPB = "explicit_potential_v1" as const;

/** The core refuses a larger slope, which catches one typed in meV/K. */
export const MAX_OFFSET_SLOPE_EV_PER_K = 2e-3;

/** Filled by a level the user sets and a fit moves, E_F or μ, and not by a fixed n − p. */
export const fillsByLevel = (
  parameterization: Selection["parameterization"],
): boolean =>
  parameterization === "explicit_fermi_v1" ||
  parameterization === "explicit_potential_v1";

export const isExplicitDpb = (
  selection: Pick<Selection, "model" | "parameterization">,
): boolean =>
  selection.model === "dpb" && selection.parameterization !== undefined;

/** A linear Δ(T) does not hold down to 0 K, so bands filled by E_F there take no slope. */
export const takesOffsetSlope = (
  selection: Pick<Selection, "model" | "parameterization">,
): boolean =>
  selection.model === "dpb" &&
  selection.parameterization === "explicit_potential_v1";

/** dΔ/dT in eV/K, and 0 where the bands take none. */
export const offsetSlope = (
  selection: Pick<
    Selection,
    "model" | "parameterization" | "bandOffsetSlopeEvPerK"
  >,
): number =>
  takesOffsetSlope(selection) ? (selection.bandOffsetSlopeEvPerK ?? 0) : 0;

export const explicitDpbInputs = (selection: Selection) => {
  const { model, parameterization, carrierType } = selection;

  if (model !== "dpb" || parameterization === undefined) {
    return {};
  }
  const band_configuration = selection.bandConfiguration ?? "vb_cb";

  if (parameterization === "explicit_density_v1") {
    return {
      parameterization,
      band_configuration,
      net_electron_density_per_m3: selection.netElectronDensityPerM3 ?? null,
    };
  }
  const slope = offsetSlope(selection);

  return {
    parameterization,
    band_configuration,
    ...(carrierType === undefined ? {} : { carrier_type: carrierType }),
    ...(slope === 0 ? {} : { band_offset_slope_ev_per_k: slope }),
  };
};

/** A same-type pair has no finite-temperature solution at zero carrier density. */
export const isValidCarrierDensity = (selection: Selection): boolean => {
  if (
    selection.parameterization !== "explicit_density_v1" ||
    !isExplicitDpb(selection)
  ) {
    return true;
  }
  const { bandConfiguration = "vb_cb", netElectronDensityPerM3: density } =
    selection;

  if (density === undefined || !Number.isFinite(density)) {
    return false;
  }

  if (bandConfiguration === "cb_cb") {
    return density > 0;
  }

  if (bandConfiguration === "vb_vb") {
    return density < 0;
  }

  return true;
};

/**
 * Held in S and S + ρ. In S + ρ + R_H with E_F or μ as the parameter, m₁ moves only n and so R_H, and is
 * fitted unless the padlock holds it; an archived fixed-density session, where m₁ also moves μ(T),
 * keeps it held unless released.
 */
export const heldForFit = (
  selection: Pick<
    Selection,
    "model" | "parameterization" | "fitMode" | "fitAbsoluteMass"
  >,
  held: readonly string[],
): string[] =>
  isExplicitDpb(selection) &&
  !(
    selection.fitMode === "dpb_s_rho_rh" &&
    (fillsByLevel(selection.parameterization)
      ? selection.fitAbsoluteMass !== false
      : selection.fitAbsoluteMass === true)
  )
    ? [...new Set([...held, "m1"])].sort()
    : [...held];

const { explicitDpb: text } = FIT_MODEL_STRINGS;

const CARRIER_MESSAGES: Readonly<Record<string, string | undefined>> = {
  fermi_energy_unoccupied_bands: text.unoccupiedBands,
  fermi_energy_carrier_mismatch: text.carrierMismatch,
  chemical_potential_unoccupied_bands: text.potentialUnoccupiedBands,
  chemical_potential_carrier_mismatch: text.potentialCarrierMismatch,
};

export const carrierValidationMessage = (
  details: readonly ApiErrorDetail[],
) => {
  for (const { code } of details) {
    const message = CARRIER_MESSAGES[code];

    if (message !== undefined) {
      return message;
    }
  }

  return null;
};
