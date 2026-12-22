import { explicitDpbInputs } from "./explicit-dpb";
import type { Selection } from "./selection-state";

export const THREE_BAND_MODEL = "tpb";

export const KANE_PARABOLIC_MODEL = "kpb";

export type BandType = "vb" | "cb";

export type BandShape = "parabolic" | "kane";

export const MAX_VALLEYS = 64;

/** One band of a composition: its type and its valley count Nᵢ without spin. */
export interface CompositionBand {
  type: BandType;
  valleys: number;
  /** Parabolic when absent; Kane + parabolic has one Kane band. */
  shape?: BandShape;
}

export const DEFAULT_BANDS: readonly CompositionBand[] = [
  { type: "vb", valleys: 1 },
  { type: "cb", valleys: 1 },
  { type: "vb", valleys: 1 },
];

export const DEFAULT_KANE_BANDS: readonly CompositionBand[] = [
  { type: "vb", valleys: 1, shape: "kane" },
  { type: "vb", valleys: 1, shape: "parabolic" },
];

const isThreeBand = (selection: Pick<Selection, "model">): boolean =>
  selection.model === THREE_BAND_MODEL;

export const isKaneParabolic = (selection: Pick<Selection, "model">): boolean =>
  selection.model === KANE_PARABOLIC_MODEL;

export const isComposition = (selection: Pick<Selection, "model">): boolean =>
  isThreeBand(selection) || isKaneParabolic(selection);

export const compositionBands = (
  selection: Pick<Selection, "bands" | "model">,
): CompositionBand[] => {
  const defaults = isKaneParabolic(selection)
    ? DEFAULT_KANE_BANDS
    : DEFAULT_BANDS;
  const bands =
    selection.bands?.length === defaults.length ? selection.bands : defaults;

  return bands.map((band) => ({ ...band }));
};

/** A bad count is never rounded or replaced: calculation waits for the user. */
export const hasValidValleys = (
  selection: Pick<Selection, "bands" | "model">,
): boolean =>
  compositionBands(selection).every(
    ({ valleys }) =>
      Number.isInteger(valleys) && valleys >= 1 && valleys <= MAX_VALLEYS,
  );

export const compositionInputs = (
  selection: Pick<Selection, "model" | "bands">,
) =>
  isComposition(selection)
    ? {
        parameterization: "band_composition_v1" as const,
        bands: compositionBands(selection),
      }
    : {};

export const bandInputs = (selection: Selection) =>
  isComposition(selection)
    ? compositionInputs(selection)
    : explicitDpbInputs(selection);

/** A composition sends its own in `bands`; these stay 1, which the API requires. */
export const twoBandDegeneracy = (selection: Selection) =>
  isComposition(selection)
    ? {}
    : {
        band_1_degeneracy: selection.band1Degeneracy,
        band_2_degeneracy: selection.band2Degeneracy,
      };
