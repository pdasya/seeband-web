import { SESSION_STRINGS } from "../config/strings";
import { lastDrop, shortNumber, trendLines } from "../lib/iteration-trace";
import type { IterationPoint } from "../model/store";

const { trend: text } = SESSION_STRINGS.fit;
const WIDTH = 44;
const HEIGHT = 28;

/** Short enough for the header: an early χ² far from the data can be 1e40. */
const compact = (value: number): string =>
  shortNumber(value, value >= 1e5 ? 2 : 4);

const trendTitle = (
  upTo: readonly IterationPoint[],
  last: IterationPoint,
): string => {
  const drop = lastDrop(upTo);

  return [
    text.stages[last.stage],
    text.atIteration(last.iteration),
    drop === null || drop <= 0 ? null : text.drop(shortNumber(drop, 2)),
  ]
    .filter((part) => part !== null)
    .join(" · ");
};

/** The quick pass's χ² is on a few points, so it shows the stage instead. */
export const IterationTrend = ({
  trace,
  line = true,
  shown,
}: {
  trace: readonly IterationPoint[];
  line?: boolean;
  shown?: number | undefined;
}) => {
  const lines = trendLines(trace, WIDTH, HEIGHT);
  const upTo = shown === undefined ? trace : trace.slice(0, shown + 1);
  const last = upTo.at(-1);

  if (lines === null || last === undefined) {
    return null;
  }
  const title = trendTitle(upTo, last);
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
};
