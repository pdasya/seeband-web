import type { CompositionBand } from "./composition";

/**
 * How explicit DPB gives its filling: a fixed n − p, or μ at 300 K. E_F at 0 K comes only in files
 * saved before version 6, which are converted when they open.
 */
type DpbParameterization =
  "explicit_density_v1" | "explicit_fermi_v1" | "explicit_potential_v1";

export interface Selection {
  parameterization?: DpbParameterization;
  bands?: CompositionBand[];
  carrierType?: "p" | "n" | undefined;
  bandConfiguration?: "vb_vb" | "vb_cb" | "cb_cb";
  netElectronDensityPerM3?: number | undefined;
  /** dΔ/dT, which a fit never changes; read through `offsetSlope`, as only μ at 300 K takes it. */
  bandOffsetSlopeEvPerK?: number | undefined;
  /** False holds m₁ in an explicit DPB S + ρ + R_H fit; unset or true fits it (`heldForFit`). */
  fitAbsoluteMass?: boolean | undefined;
  legacySource?: string | undefined;
  /** The E_F values, bounds and holds of a session saved with E_F, as JSON; kept, never used. */
  fermiEnergySource?: string | undefined;
  model: string | null;
  fitMode: string | null;
  scattering: string | null;
  band1Degeneracy: number;
  band2Degeneracy: number;
  minTemperatureK: number | null;
  maxTemperatureK: number | null;
}

export type ModelSettings = Pick<
  Selection,
  "fitMode" | "scattering" | "band1Degeneracy" | "band2Degeneracy"
>;
