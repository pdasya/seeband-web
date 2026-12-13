import type { CalcResponse } from "@/api/client";

/**
 * The charts glide to each new answer, of a fit's iteration or of a slider's move, and the parameter
 * values to each iteration of a fit, instead of jumping to it. What is drawn between two answers
 * blends the two computed states: it is not a model result, and every glide ends exactly on the
 * computed one. Curves that cannot blend, on another temperature grid, show at once.
 */

/** The time constant of a glide: after it, about 63 % of the way is gone. */
export const GLIDE_TIME_MS = 300;
/** A glide that has not reached its target this long after the target came ends on it. */
export const SETTLE_MS = 1500;
/** How long values still glide after a fit ends, so that they reach its result smoothly. */
export const FIT_TAIL_MS = 2500;
/** Values this close, relative to their size, have reached their target. */
const NEAR = 1e-4;
/** A longer frame, as after a hidden tab, moves no further than this one would. */
const MAX_FRAME_MS = 100;

/** The share of the remaining way that a frame of `frameMs` covers. */
export function glideFraction(frameMs: number): number {
  const ms = Math.min(Math.max(frameMs, 0), MAX_FRAME_MS);
  return 1 - Math.exp(-ms / GLIDE_TIME_MS);
}

/**
 * A share `fraction` of the way from `from` to `to`: on a log scale between two positive values,
 * as many parameters and curves span decades, and on a linear scale otherwise.
 */
export function blend(
  from: number,
  to: number,
  fraction: number,
  logScale = from > 0 && to > 0,
): number {
  if (from === to || !Number.isFinite(from) || !Number.isFinite(to)) {
    return to;
  }
  if (fraction >= 1) {
    return to;
  }
  return logScale
    ? from * (to / from) ** fraction
    : from + (to - from) * fraction;
}

export function near(a: number, b: number): boolean {
  return (
    a === b || Math.abs(a - b) <= NEAR * Math.max(Math.abs(a), Math.abs(b))
  );
}

export type Values = Readonly<Record<string, number>>;

/** Each value a share of the way to its target; a new name takes its target at once. */
export function blendValues(
  from: Values,
  to: Values,
  fraction: number,
): Values {
  const out: Record<string, number> = {};
  for (const [name, value] of Object.entries(to)) {
    const start = from[name];
    out[name] = start === undefined ? value : blend(start, value, fraction);
  }
  return out;
}

export function valuesNear(a: Values, b: Values): boolean {
  return Object.entries(b).every(
    ([name, value]) => a[name] !== undefined && near(a[name], value),
  );
}

type Curve = readonly (number | null)[];

function sameGrid(a: readonly number[], b: readonly number[]): boolean {
  return a.length === b.length && a.every((t, i) => t === b[i]);
}

/**
 * The curves of `to` a share of the way from those of `from`, with everything else of `to`, or
 * null where the two cannot blend: another temperature grid, or no curves before.
 */
export function blendCalc(
  from: CalcResponse | null,
  to: CalcResponse | null,
  fraction: number,
): CalcResponse | null {
  if (
    from === null ||
    to === null ||
    !sameGrid(from.temperature_k, to.temperature_k)
  ) {
    return null;
  }
  const curves: Record<string, Curve> = {};
  for (const [name, target] of Object.entries(to.curves)) {
    const start = from.curves[name];
    if (start?.length !== target.length) {
      curves[name] = target;
      continue;
    }
    // One scale for the whole curve: points blended on different scales would put kinks in it
    // that neither curve has, as near a sign change of S.
    const positive = (curve: Curve) =>
      curve.every((value) => value === null || value > 0);
    const logScale = positive(start) && positive(target);
    curves[name] = target.map((value, i) => {
      const before = start[i];
      return value === null || before === null || before === undefined
        ? value
        : blend(before, value, fraction, logScale);
    });
  }
  return { ...to, curves: curves as CalcResponse["curves"] };
}

export function calcNear(
  a: CalcResponse | null,
  b: CalcResponse | null,
): boolean {
  if (a === null || b === null) {
    return a === b;
  }
  return Object.entries(b.curves).every(([name, target]) => {
    const shown = a.curves[name];
    return (
      shown?.length === target.length &&
      target.every((value, i) => {
        const before = shown[i];
        return value === null || before === null || before === undefined
          ? value === before
          : near(before, value);
      })
    );
  });
}
