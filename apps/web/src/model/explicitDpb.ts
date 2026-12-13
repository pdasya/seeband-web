import type { ApiErrorDetail } from "@/api/errors";
import { STRINGS } from "@/strings";
import type { Selection } from "@/session/store";

export function isExplicitDpb(
  selection: Pick<Selection, "model" | "parameterization">,
): boolean {
  return (
    selection.model === "dpb" &&
    (selection.parameterization === "explicit_density_v1" ||
      selection.parameterization === "explicit_fermi_v1")
  );
}

export function explicitDpbInputs(selection: Selection) {
  if (
    selection.model === "dpb" &&
    selection.parameterization === "explicit_fermi_v1"
  )
    return {
      parameterization: "explicit_fermi_v1" as const,
      band_configuration: selection.bandConfiguration ?? "vb_cb",
      ...(selection.carrierType === undefined
        ? {}
        : { carrier_type: selection.carrierType }),
    };
  return isExplicitDpb(selection)
    ? {
        parameterization: "explicit_density_v1" as const,
        band_configuration: selection.bandConfiguration ?? "vb_cb",
        net_electron_density_per_m3: selection.netElectronDensityPerM3 ?? null,
      }
    : {};
}

/** A same-type pair has no finite-temperature solution at zero carrier density. */
export function isValidCarrierDensity(selection: Selection): boolean {
  if (
    selection.parameterization !== "explicit_density_v1" ||
    !isExplicitDpb(selection)
  )
    return true;
  const { band_configuration, net_electron_density_per_m3: density } =
    explicitDpbInputs(selection);
  if (density == null || !Number.isFinite(density)) return false;
  if (band_configuration === "cb_cb") return density > 0;
  if (band_configuration === "vb_vb") return density < 0;
  return true;
}

/**
 * The held parameters a fit sends. Explicit DPB holds m₁ in S and S + ρ. In S + ρ + R_H, with E_F
 * as the parameter (explicit_fermi_v1), m₁ moves neither S nor ρ, only n and so R_H, and is
 * fitted by default (project owner, 2026-12-13); the padlock holds it (`fitAbsoluteMass` false).
 * An archived fixed-density session (explicit_density_v1), where m₁ also moves μ(T) and so S and
 * ρ, keeps it held unless released (`fitAbsoluteMass` true), as before.
 */
export function heldForFit(
  selection: Pick<
    Selection,
    "model" | "parameterization" | "fitMode" | "fitAbsoluteMass"
  >,
  held: readonly string[],
): string[] {
  return isExplicitDpb(selection) &&
    !(
      selection.fitMode === "dpb_s_rho_rh" &&
      (selection.parameterization === "explicit_fermi_v1"
        ? selection.fitAbsoluteMass !== false
        : selection.fitAbsoluteMass === true)
    )
    ? [...new Set([...held, "m1"])].sort()
    : [...held];
}

/** Validation details shared by live transport curves and fits. */
export function carrierValidationMessage(details: readonly ApiErrorDetail[]) {
  for (const { code } of details) {
    if (code === "fermi_energy_unoccupied_bands")
      return STRINGS.explicitDpb.unoccupiedBands;
    if (code === "fermi_energy_carrier_mismatch")
      return STRINGS.explicitDpb.carrierMismatch;
  }
  return null;
}
