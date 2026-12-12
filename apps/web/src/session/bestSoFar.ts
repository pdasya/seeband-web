import type { IterationPoint } from "@/session/store";

/**
 * The run an iteration belongs to: the fit itself, or one of its subset runs (TPB's two-band runs,
 * one per subset and stage). A start label is `start`, `subset:start` or `subset:stage:start`.
 */
function runOf(point: IterationPoint): string {
  const label = point.start ?? "";
  const cut = label.lastIndexOf(":");
  return cut < 0 ? "" : label.slice(0, cut);
}

/**
 * The index of the best iteration so far that compares with the last: the lowest χ² of the last
 * one's stage and run, or null without iterations. The engine also sends starts worse than an
 * earlier one, so the last iteration need not be it.
 */
export function bestSoFar(trace: readonly IterationPoint[]): number | null {
  const last = trace.at(-1);
  if (last === undefined) return null;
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
}
