import type { Quantity } from "@shared/api";

import type { InterpolationState } from "../model/types";

export interface LimitedRange {
  quantity: Quantity;
  minK: number;
  maxK: number;
}

/** As the fit range alone would claim more; none while new values are on their way. */
export const limitedRanges = (
  interpolation: Pick<InterpolationState, "enabled" | "loading" | "values">,
  quantities: readonly Quantity[],
): LimitedRange[] => {
  if (!interpolation.enabled || interpolation.loading) {
    return [];
  }

  return quantities.flatMap((quantity) => {
    const result = interpolation.values[quantity];

    if (result?.range_limited !== true || result.temperature_k.length === 0) {
      return [];
    }

    return [
      {
        quantity,
        minK: Math.min(...result.temperature_k),
        maxK: Math.max(...result.temperature_k),
      },
    ];
  });
};
