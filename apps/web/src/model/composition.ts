import type { Selection } from "@/session/store";
import { explicitDpbInputs } from "@/model/explicitDpb";

/** The model of three parabolic bands (#282), which takes `band_composition_v1`. */
export const THREE_BAND_MODEL = "tpb";

export type BandType = "vb" | "cb";

/** The API's largest valley count of a band. */
export const MAX_VALLEYS = 64;

/** One band of a composition: its type and its valley count Nᵢ without spin. */
export interface CompositionBand {
  type: BandType;
  valleys: number;
}

/** The design's first visit (§1.2): VB₁, CB₂ and VB₃, one valley each. */
export const DEFAULT_BANDS: readonly CompositionBand[] = [
  { type: "vb", valleys: 1 },
  { type: "cb", valleys: 1 },
  { type: "vb", valleys: 1 },
];

export function isThreeBand(selection: Pick<Selection, "model">): boolean {
  return selection.model === THREE_BAND_MODEL;
}

/** The bands a request sends: the session's, or the defaults before any change. */
export function compositionBands(
  selection: Pick<Selection, "bands">,
): CompositionBand[] {
  return (selection.bands ?? DEFAULT_BANDS).map((band) => ({ ...band }));
}

/**
 * Whether every valley count is a positive integer, as the API requires. A count that is not is
 * never rounded or replaced: calculation waits until the user gives one (TDD §15, Q2).
 */
export function hasValidValleys(selection: Pick<Selection, "bands">): boolean {
  return compositionBands(selection).every(
    ({ valleys }) =>
      Number.isInteger(valleys) && valleys >= 1 && valleys <= MAX_VALLEYS,
  );
}

/** The inputs of `band_composition_v1` for a three-band selection, and none otherwise. */
export function compositionInputs(
  selection: Pick<Selection, "model" | "bands">,
) {
  return isThreeBand(selection)
    ? {
        parameterization: "band_composition_v1" as const,
        bands: compositionBands(selection),
      }
    : {};
}

/** The band inputs every request of the selection sends: three bands', explicit DPB's, or none. */
export function bandInputs(selection: Selection) {
  return isThreeBand(selection)
    ? compositionInputs(selection)
    : explicitDpbInputs(selection);
}

/**
 * The valley counts of the two-band request fields. Three bands give theirs in `bands`, so these
 * stay at their default of 1, which the API requires of a mode without them.
 */
export function twoBandDegeneracy(selection: Selection) {
  return isThreeBand(selection)
    ? {}
    : {
        band_1_degeneracy: selection.band1Degeneracy,
        band_2_degeneracy: selection.band2Degeneracy,
      };
}
