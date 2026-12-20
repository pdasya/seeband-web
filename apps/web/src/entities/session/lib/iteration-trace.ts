import { coreToDisplay, parameterSymbol } from "@entities/fit-model/@x/session";
import type { FitModeDescription } from "@shared/api";
import { formatNumber } from "@shared/lib/numbers";

import type { FitState, IterationPoint } from "../model/store";

export function traceOf(fit: FitState): readonly IterationPoint[] {
  return fit.status === "running" ||
    fit.status === "stopped" ||
    fit.status === "done"
    ? (fit.trace ?? [])
    : [];
}

export function shortNumber(value: number, digits = 4): string {
  return formatNumber(Number(value.toPrecision(digits)));
}

export function seconds(value: number): string {
  return formatNumber(Math.round(value * 100) / 100);
}

function continues(
  before: IterationPoint | undefined,
  point: IterationPoint,
): before is IterationPoint {
  return (
    before !== undefined &&
    before.stage === point.stage &&
    before.start === point.start
  );
}

export function lastDrop(trace: readonly IterationPoint[]): number | null {
  const last = trace.at(-1);
  const before = trace.at(-2);

  return last === undefined || !continues(before, last)
    ? null
    : before.chi2 - last.chi2;
}

export interface TrendLines {
  /** SVG polyline points of each refinement in turn; a new stage or start breaks the line. */
  segments: { quick: boolean; points: string }[];
  last: { x: number; y: number };
}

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
  const at = (i: number) =>
    `${x(i).toFixed(1)},${y(logs[i] ?? low).toFixed(1)}`;
  const segments: TrendLines["segments"] = [];
  trace.forEach((point, i) => {
    const current = segments.at(-1);

    if (current !== undefined && continues(trace[i - 1], point)) {
      current.points += ` ${at(i)}`;
    } else {
      segments.push({ quick: point.stage === "quick", points: at(i) });
    }
  });
  const end = trace.length - 1;

  return {
    // A single point draws nothing; the dot marks the last.
    segments: segments.filter(({ points }) => points.includes(" ")),
    last: { x: x(end), y: y(logs[end] ?? low) },
  };
}

export interface LogRow {
  iteration: number;
  chi2: number;
  delta: number | null;
  elapsedS: number;
  /** Relative to its value, and only within the same start; `change` is in its display unit. */
  moved: { symbol: string; change: number; unit: string } | null;
  begins: "all" | "final" | "result" | "start" | null;
}

function beginning(
  before: IterationPoint | undefined,
  point: IterationPoint,
  same: boolean,
): LogRow["begins"] {
  if (before === undefined || same) return null;

  if (before.stage !== point.stage && point.stage !== "quick") {
    return point.stage;
  }

  return "start";
}

export function logRows(
  trace: readonly IterationPoint[],
  mode: FitModeDescription | undefined,
): LogRow[] {
  const rows = trace.map((point, i): LogRow => {
    const before = i === 0 ? undefined : trace[i - 1];
    const same = continues(before, point);
    let moved: LogRow["moved"] = null;
    let largest = 0;

    // A new stage refines the same start further; a new start is another minimum.
    if (before !== undefined && before.start === point.start) {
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
            unit: parameter.display_unit,
          };
        }
      }
    }

    return {
      iteration: point.iteration,
      chi2: point.chi2,
      delta: same ? point.chi2 - before.chi2 : null,
      elapsedS: point.elapsedS,
      moved,
      begins: beginning(before, point, same),
    };
  });

  return rows.reverse();
}
