import { formatNumber, parseNumber } from "@shared/lib/numbers";

import { MAX_OFFSET_SLOPE_EV_PER_K } from "../model/explicit-dpb";
import { shortened, tidy } from "../model/parameters";

// The field and the tables show 10⁻⁴ eV/K. Divided by a whole number, 1.8 gives 0.00018 exactly.
const PER_EV_PER_K = 1e4;

export const SLOPE_LIMIT = formatNumber(
  tidy(MAX_OFFSET_SLOPE_EV_PER_K * PER_EV_PER_K),
);

export const shownSlope = (evPerK: number): string =>
  formatNumber(shortened(evPerK * PER_EV_PER_K));

/** In eV/K, or null when the text is no slope the server takes. */
export const typedSlope = (text: string): number | null => {
  const typed = parseNumber(text);
  const evPerK = typed === null ? null : typed / PER_EV_PER_K;

  // Adding 0 turns -0 into 0, so that no "-0" is stored.
  return evPerK === null || Math.abs(evPerK) > MAX_OFFSET_SLOPE_EV_PER_K
    ? null
    : evPerK + 0;
};
