import type { CompositionBand } from "./composition";

export interface Selection {
  parameterization?: "explicit_density_v1" | "explicit_fermi_v1";
  bands?: CompositionBand[];
  carrierType?: "p" | "n" | undefined;
  bandConfiguration?: "vb_vb" | "vb_cb" | "cb_cb";
  netElectronDensityPerM3?: number | undefined;
  /** False holds m₁ in an explicit DPB S + ρ + R_H fit; unset or true fits it (`heldForFit`). */
  fitAbsoluteMass?: boolean | undefined;
  legacySource?: string | undefined;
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
