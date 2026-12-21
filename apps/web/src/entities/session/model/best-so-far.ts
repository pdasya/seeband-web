import type { IterationPoint } from "./store";

/**
 * The fit itself or one of TPB's subset runs; labels are `start`, `subset:start` or
 * `subset:stage:start`.
 */
const runOf = (point: IterationPoint): string => {
  const label = point.start ?? "";
  const cut = label.lastIndexOf(":");

  return cut < 0 ? "" : label.slice(0, cut);
};

/** Lowest χ² of the last stage and run: the engine also sends starts worse than an earlier one. */
export const bestSoFar = (trace: readonly IterationPoint[]): number | null => {
  const last = trace.at(-1);

  if (last === undefined) {
    return null;
  }
  const run = runOf(last);
  let best = trace.length - 1;
  trace.forEach((point, i) => {
    const current = trace[best];

    if (
      current !== undefined &&
      point.stage === last.stage &&
      runOf(point) === run &&
      point.chi2 < current.chi2
    ) {
      best = i;
    }
  });

  return best;
};
