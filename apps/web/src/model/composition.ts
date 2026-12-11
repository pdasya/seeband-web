import type { Selection } from "@/session/store";
import { explicitDpbInputs } from "@/model/explicitDpb";

/** The model of three parabolic bands (#282), which takes `band_composition_v1`. */
export const THREE_BAND_MODEL = "tpb";

/** One Kane band and one parabolic band (#284), which take `band_composition_v1` too. */
export const KANE_PARABOLIC_MODEL = "kpb";

export type BandType = "vb" | "cb";

/** The shape of a band's dispersion. */
export type BandShape = "parabolic" | "kane";

/** The API's largest valley count of a band. */
export const MAX_VALLEYS = 64;

/** One band of a composition: its type and its valley count Nᵢ without spin. */
export interface CompositionBand {
  type: BandType;
  valleys: number;
  /** Parabolic when absent; Kane + parabolic has one Kane band. */
  shape?: BandShape;
}

/** The design's first visit (§1.2): VB₁, CB₂ and VB₃, one valley each. */
export const DEFAULT_BANDS: readonly CompositionBand[] = [
  { type: "vb", valleys: 1 },
  { type: "cb", valleys: 1 },
  { type: "vb", valleys: 1 },
];

/** Kane + parabolic's first visit: a Kane VB₁ and a parabolic VB₂, one valley each. */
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

/** A model whose bands are sent as a `band_composition_v1` list: three bands or Kane + parabolic. */
export function isComposition(selection: Pick<Selection, "model">): boolean {
  return isThreeBand(selection) || isKaneParabolic(selection);
}

/** The bands a request sends: the session's, or the model's defaults before any change. */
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

/**
 * Whether every valley count is a positive integer, as the API requires. A count that is not is
 * never rounded or replaced: calculation waits until the user gives one (TDD §15, Q2).
 */
export function hasValidValleys(
  selection: Pick<Selection, "bands" | "model">,
): boolean {
  return compositionBands(selection).every(
    ({ valleys }) =>
      Number.isInteger(valleys) && valleys >= 1 && valleys <= MAX_VALLEYS,
  );
}

/** The inputs of `band_composition_v1` for a composition selection, and none otherwise. */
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

/** The band inputs every request of the selection sends: a composition's, explicit DPB's, or none. */
export function bandInputs(selection: Selection) {
  return isComposition(selection)
    ? compositionInputs(selection)
    : explicitDpbInputs(selection);
}

/**
 * The valley counts of the two-band request fields. A composition gives its own in `bands`, so these
 * stay at their default of 1, which the API requires of a mode without them.
 */
export function twoBandDegeneracy(selection: Selection) {
  return isComposition(selection)
    ? {}
    : {
        band_1_degeneracy: selection.band1Degeneracy,
        band_2_degeneracy: selection.band2Degeneracy,
      };
}
