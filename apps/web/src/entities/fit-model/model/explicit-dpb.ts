import type { ApiErrorDetail } from "@shared/api";

import { FIT_MODEL_STRINGS } from "../config/strings";
import type { Selection } from "./selection-state";

export const isExplicitDpb = (
  selection: Pick<Selection, "model" | "parameterization">,
): boolean =>
  selection.model === "dpb" &&
  (selection.parameterization === "explicit_density_v1" ||
    selection.parameterization === "explicit_fermi_v1");

export const explicitDpbInputs = (selection: Selection) => {
  if (
    selection.model === "dpb" &&
    selection.parameterization === "explicit_fermi_v1"
  ) {
    return {
      parameterization: "explicit_fermi_v1" as const,
      band_configuration: selection.bandConfiguration ?? "vb_cb",
      ...(selection.carrierType === undefined
        ? {}
        : { carrier_type: selection.carrierType }),
    };
  }

  return isExplicitDpb(selection)
    ? {
        parameterization: "explicit_density_v1" as const,
        band_configuration: selection.bandConfiguration ?? "vb_cb",
        net_electron_density_per_m3: selection.netElectronDensityPerM3 ?? null,
      }
    : {};
};

/** A same-type pair has no finite-temperature solution at zero carrier density. */
export const isValidCarrierDensity = (selection: Selection): boolean => {
  if (
    selection.parameterization !== "explicit_density_v1" ||
    !isExplicitDpb(selection)
  ) {
    return true;
  }
  const { band_configuration, net_electron_density_per_m3: density } =
    explicitDpbInputs(selection);

  if (density == null || !Number.isFinite(density)) {
    return false;
  }

  if (band_configuration === "cb_cb") {
    return density > 0;
  }

  if (band_configuration === "vb_vb") {
    return density < 0;
  }

  return true;
};

/**
 * Held in S and S + ρ. In S + ρ + R_H with E_F as the parameter, m₁ moves only n and so R_H, and is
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
    (selection.parameterization === "explicit_fermi_v1"
      ? selection.fitAbsoluteMass !== false
      : selection.fitAbsoluteMass === true)
  )
    ? [...new Set([...held, "m1"])].sort()
    : [...held];

export const carrierValidationMessage = (
  details: readonly ApiErrorDetail[],
) => {
  for (const { code } of details) {
    if (code === "fermi_energy_unoccupied_bands") {
      return FIT_MODEL_STRINGS.explicitDpb.unoccupiedBands;
    }

    if (code === "fermi_energy_carrier_mismatch") {
      return FIT_MODEL_STRINGS.explicitDpb.carrierMismatch;
    }
  }

  return null;
};
