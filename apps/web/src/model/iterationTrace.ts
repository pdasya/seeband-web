import type { FitModeDescription } from "@/model/selection";
import { formatNumber } from "@/lib/numbers";
import { coreToDisplay, parameterSymbol } from "@/model/parameters";
import type { FitState, IterationPoint } from "@/session/store";

/** The engine's iterations of the fit on screen, oldest first; empty for a fit that sent none. */
export function traceOf(fit: FitState): readonly IterationPoint[] {
  return fit.status === "running" ||
    fit.status === "stopped" ||
    fit.status === "done"
    ? (fit.trace ?? [])
    : [];
}

/** A number to `digits` significant figures, as the screen writes numbers. */
export function shortNumber(value: number, digits = 4): string {
  return formatNumber(Number(value.toPrecision(digits)));
}

/** How much the last iteration lowered χ², or null where it began a stage. */
export function lastDrop(trace: readonly IterationPoint[]): number | null {
  const last = trace.at(-1);
  const before = trace.at(-2);
  return last === undefined ||
    before === undefined ||
    before.stage !== last.stage
    ? null
    : before.chi2 - last.chi2;
}

export interface TrendLines {
  /** SVG polyline points of the quick pass, and of the stages on every point. */
  quick: string;
  rest: string;
  last: { x: number; y: number };
}

/** χ² by iteration on a log scale, drawn into `width` × `height` with `pad` at the sides. */
export function trendLines(
  trace: readonly IterationPoint[],
  width: number,
  height: number,
  pad = 2,
): TrendLines | null {
  if (trace.length === 0) {
    return null;
  }
  const logs = trace.map(({ chi2 }) => Math.log10(Math.max(chi2, 1e-300)));
  const low = Math.min(...logs);
  const high = Math.max(...logs);
  const span = high - low || 1;
  const x = (i: number) =>
    trace.length === 1
      ? width / 2
      : pad + (i / (trace.length - 1)) * (width - 2 * pad);
  const y = (v: number) => pad + (1 - (v - low) / span) * (height - 2 * pad);
  const points = (quick: boolean) =>
    trace
      .map((point, i) => ({ point, i }))
      .filter(({ point }) => (point.stage === "quick") === quick)
      .map(({ i }) => `${x(i).toFixed(1)},${y(logs[i] ?? low).toFixed(1)}`)
      .join(" ");
  const end = trace.length - 1;
  return {
    quick: points(true),
    rest: points(false),
    last: { x: x(end), y: y(logs[end] ?? low) },
  };
}

export interface LogRow {
  iteration: number;
  chi2: number;
  /** χ² minus the previous row's, null where the row begins a stage. */
  delta: number | null;
  elapsedS: number;
  /** The parameter that moved most since the previous row, relative to its value. */
  moved: { symbol: string; change: number } | null;
  /** The stage this row begins, other than the first. */
  begins: "all" | "final" | null;
}

/** The rows of the iteration log, newest first, with changes in the units the screen shows. */
export function logRows(
  trace: readonly IterationPoint[],
  mode: FitModeDescription | undefined,
): LogRow[] {
  const rows = trace.map((point, i): LogRow => {
    const before = i === 0 ? undefined : trace[i - 1];
    const sameStage = before !== undefined && before.stage === point.stage;
    let moved: LogRow["moved"] = null;
    let largest = 0;
    if (before !== undefined) {
      for (const parameter of mode?.parameters ?? []) {
        const now = point.parameters[parameter.name];
        const then = before.parameters[parameter.name];
        if (now == null || then == null || now === then) continue;
        const relative =
          Math.abs(now - then) / Math.max(Math.abs(then), Number.MIN_VALUE);
        if (relative > largest) {
          largest = relative;
          moved = {
            symbol: parameterSymbol(parameter.name),
            change:
              coreToDisplay(parameter, now) - coreToDisplay(parameter, then),
          };
        }
      }
    }
    return {
      iteration: point.iteration,
      chi2: point.chi2,
      delta: sameStage ? point.chi2 - before.chi2 : null,
      elapsedS: point.elapsedS,
      moved,
      begins:
        before !== undefined && !sameStage && point.stage !== "quick"
          ? point.stage
          : null,
    };
  });
  return rows.reverse();
}
