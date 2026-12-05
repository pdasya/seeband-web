import { lastDrop, shortNumber, trendLines } from "@/model/iterationTrace";
import type { IterationPoint } from "@/session/store";
import { STRINGS } from "@/strings";

const { trend: text } = STRINGS.fit;
const WIDTH = 44;
const HEIGHT = 18;

/** Short enough for the header: an early χ² far from the data can be 1e40. */
function compact(value: number): string {
  return value >= 1e5
    ? value.toExponential(1).replace("e+", "e").replace(".", ",")
    : shortNumber(value);
}

/**
 * The Fit header's small χ² line while a fit runs or after a stop: χ² by iteration on a log scale,
 * the quick pass grey, then the latest χ². Its title adds the iteration and how much it lowered χ²,
 * which the header has no room for beside its buttons; the Result panel's log has them all.
 */
export function IterationTrend({
  trace,
}: {
  trace: readonly IterationPoint[];
}) {
  const lines = trendLines(trace, WIDTH, HEIGHT);
  const last = trace.at(-1);
  if (lines === null || last === undefined) {
    return null;
  }
  const drop = lastDrop(trace);
  const title = [
    text.atIteration(last.iteration),
    drop === null || drop <= 0 ? null : text.drop(shortNumber(drop, 2)),
  ]
    .filter((part) => part !== null)
    .join(" · ");
  return (
    <span
      className="inline-flex items-center gap-1.5 text-xs whitespace-nowrap text-muted-foreground"
      data-testid="iteration-trend"
      title={title}
    >
      <svg
        width={WIDTH}
        height={HEIGHT}
        viewBox={`0 0 ${String(WIDTH)} ${String(HEIGHT)}`}
        role="img"
        aria-label={text.label}
        className="flex-none"
      >
        {lines.quick !== "" && (
          <polyline
            points={lines.quick}
            fill="none"
            strokeWidth={1.5}
            className="stroke-muted-foreground/50"
          />
        )}
        {lines.rest !== "" && (
          <polyline
            points={lines.rest}
            fill="none"
            strokeWidth={1.5}
            className="stroke-foreground"
          />
        )}
        <circle
          cx={lines.last.x}
          cy={lines.last.y}
          r={2.5}
          className="fill-foreground"
        />
      </svg>
      <span className="font-mono text-foreground tabular-nums">
        {text.chi2(compact(last.chi2))}
      </span>
    </span>
  );
}
