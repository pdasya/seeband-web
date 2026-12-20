import type { Selection } from "@/session/store";
import { explicitDpbInputs } from "@/model/explicitDpb";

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

export function isThreeBand(selection: Pick<Selection, "model">): boolean {
  return selection.model === THREE_BAND_MODEL;
}

export function isKaneParabolic(selection: Pick<Selection, "model">): boolean {
  return selection.model === KANE_PARABOLIC_MODEL;
}

export function isComposition(selection: Pick<Selection, "model">): boolean {
  return isThreeBand(selection) || isKaneParabolic(selection);
}

export function compositionBands(
  selection: Pick<Selection, "bands" | "model">,
): CompositionBand[] {
  const defaults = isKaneParabolic(selection)
    ? DEFAULT_KANE_BANDS
    : DEFAULT_BANDS;
  const bands =
    selection.bands?.length === defaults.length ? selection.bands : defaults;
  return bands.map((band) => ({ ...band }));
}

/** A bad count is never rounded or replaced: calculation waits for the user (TDD §15, Q2). */
export function hasValidValleys(
  selection: Pick<Selection, "bands" | "model">,
): boolean {
  return compositionBands(selection).every(
    ({ valleys }) =>
      Number.isInteger(valleys) && valleys >= 1 && valleys <= MAX_VALLEYS,
  );
}

export function compositionInputs(
  selection: Pick<Selection, "model" | "bands">,
) {
  return isComposition(selection)
    ? {
        parameterization: "band_composition_v1" as const,
        bands: compositionBands(selection),
      }
    : {};
}

export function bandInputs(selection: Selection) {
  return isComposition(selection)
    ? compositionInputs(selection)
    : explicitDpbInputs(selection);
}

/** A composition sends its own in `bands`; these stay 1, which the API requires. */
export function twoBandDegeneracy(selection: Selection) {
  return isComposition(selection)
    ? {}
    : {
        band_1_degeneracy: selection.band1Degeneracy,
        band_2_degeneracy: selection.band2Degeneracy,
      };
}
