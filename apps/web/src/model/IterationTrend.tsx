import { lastDrop, shortNumber, trendLines } from "@/model/iterationTrace";
import type { IterationPoint } from "@/session/store";
import { STRINGS } from "@/strings";

const { trend: text } = STRINGS.fit;
const WIDTH = 44;
const HEIGHT = 28;

/** Short enough for the header: an early χ² far from the data can be 1e40. */
function compact(value: number): string {
  return shortNumber(value, value >= 1e5 ? 2 : 4);
}

/**
 * The Fit header's small χ² line while a fit runs or after a stop: χ² by iteration on a log scale,
 * the quick pass grey and broken at each new stage or start, then the latest χ². The quick pass's χ²
 * is on a few points, so it shows the stage instead. Its title and the line's accessible name add the
 * stage, the iteration and how much it lowered χ²; the Result panel's log has them all.
 */
export function IterationTrend({
  trace,
  line = true,
  shown,
}: {
  trace: readonly IterationPoint[];
  /** Without the line, where the header has no room for it. */
  line?: boolean;
  /** The index of the iteration whose χ² to show, the last by default: after a stop, the kept one. */
  shown?: number | undefined;
}) {
  const lines = trendLines(trace, WIDTH, HEIGHT);
  const upTo = shown === undefined ? trace : trace.slice(0, shown + 1);
  const last = upTo.at(-1);
  if (lines === null || last === undefined) {
    return null;
  }
  const drop = lastDrop(upTo);
  const title = [
    text.stages[last.stage],
    text.atIteration(last.iteration),
    drop === null || drop <= 0 ? null : text.drop(shortNumber(drop, 2)),
  ]
    .filter((part) => part !== null)
    .join(" · ");
  const quick = last.stage === "quick";
  return (
    <span
      className="inline-flex items-center gap-1.5 text-xs whitespace-nowrap text-muted-foreground"
      data-testid="iteration-trend"
      title={title}
    >
      {line && (
        <svg
          width={WIDTH}
          height={HEIGHT}
          viewBox={`0 0 ${String(WIDTH)} ${String(HEIGHT)}`}
          role="img"
          aria-label={text.label(title)}
          // The highest and lowest χ² lie on its edges, so their line and marker show past them.
          className="flex-none overflow-visible"
        >
          {lines.segments.map(({ quick: grey, points }) => (
            <polyline
              key={points}
              points={points}
              fill="none"
              strokeWidth={1.5}
              className={
                grey ? "stroke-muted-foreground/50" : "stroke-foreground"
              }
            />
          ))}
          <circle
            cx={lines.last.x}
            cy={lines.last.y}
            r={2.5}
            className="fill-foreground"
          />
        </svg>
      )}
      <span
        className={quick ? undefined : "font-mono text-foreground tabular-nums"}
      >
        {quick ? text.quick : text.chi2(compact(last.chi2))}
      </span>
      {!line && <span className="sr-only">{title}</span>}
    </span>
  );
}
