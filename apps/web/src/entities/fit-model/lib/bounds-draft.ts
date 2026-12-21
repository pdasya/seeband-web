import type { Schema } from "@shared/api";
import { formatNumber, parseNumber } from "@shared/lib/numbers";

import { coreToDisplay, displayToCore, shownValue } from "../model/parameters";

export const shownBound = (
  parameter: Schema<"ParameterResponse">,
  core: number,
): string =>
  formatNumber(shownValue(parameter, coreToDisplay(parameter, core)));

// A default bound typed as it shows is that bound, as an energy in eV shows rounded.
const typedBound = (
  parameter: Schema<"ParameterResponse">,
  text: string,
  typed: number,
  end: "lower" | "upper",
): number => {
  const fallback = parameter.fit_bounds?.[end];

  return fallback !== undefined && text === shownBound(parameter, fallback)
    ? fallback
    : displayToCore(parameter, typed);
};

export interface BoundsDrafts {
  lower: string | null;
  upper: string | null;
}

/** The bounds the drafts give and whether they changed, or null when they are not a valid pair. */
export const committedBounds = (
  parameter: Schema<"ParameterResponse">,
  bounds: Schema<"BoundsInput">,
  drafts: BoundsDrafts,
): { bounds: Schema<"BoundsInput">; changed: boolean } | null => {
  const lowerText = drafts.lower ?? shownBound(parameter, bounds.lower);
  const upperText = drafts.upper ?? shownBound(parameter, bounds.upper);
  const lowerTyped = parseNumber(lowerText);
  const upperTyped = parseNumber(upperText);

  if (lowerTyped === null || upperTyped === null) {
    return null;
  }
  // An unchanged text keeps the exact value, which it shows shortened.
  const lowerSame = lowerText === shownBound(parameter, bounds.lower);
  const upperSame = upperText === shownBound(parameter, bounds.upper);
  const next = {
    lower: lowerSame
      ? bounds.lower
      : typedBound(parameter, lowerText, lowerTyped, "lower"),
    upper: upperSame
      ? bounds.upper
      : typedBound(parameter, upperText, upperTyped, "upper"),
  };

  if (next.lower >= next.upper) {
    return null;
  }

  return { bounds: next, changed: !lowerSame || !upperSame };
};
