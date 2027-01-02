import { formatNumber } from "@shared/lib/numbers";

import { SESSION_STRINGS } from "../config/strings";

/** In display units. */
export type Uncertainty =
  | { kind: "error"; error: number }
  | {
      kind: "range";
      low: number;
      high: number;
      /** An end where the search stopped before the curves ruled the value out. */
      lowOpen: boolean;
      highOpen: boolean;
      /** What the value may do inside it: see `uncertaintyNote` on Results. */
      source: "seebeck" | "fit" | "solutions";
    };

type Range = Extract<Uncertainty, { kind: "range" }>;

export interface ShownValue {
  value: string;
  /** Two entries, what may be added and taken off, where the two differ. */
  uncertainty: readonly string[];
}

const { results: text } = SESSION_STRINGS;

/** Digits of a value that an uncertainty far below it does not add to. */
const VALUE_DIGITS = 5;
const GROUPED_FROM = 10_000;
const GROUPS = /\B(?=(\d{3})+$)/g;

const exponentOf = (value: number): number =>
  Math.floor(Math.log10(Math.abs(value)));

/** One digit of an uncertainty, or two where the first is 1, as 0,012 is a fifth off as 0,01. */
const decimalsOf = (uncertainty: number): number => {
  const exponent = exponentOf(Number(uncertainty.toPrecision(2)));
  const leading = Number(uncertainty.toPrecision(2)) / 10 ** exponent;

  return (leading < 2 ? 1 : 0) - exponent;
};

const grouped = (number: string): string => {
  const [whole = "", decimals] = number.split(",");
  const shown =
    Math.abs(Number(whole)) >= GROUPED_FROM
      ? whole.replace(GROUPS, "\u00a0")
      : whole;

  return decimals === undefined ? shown : `${shown},${decimals}`;
};

/** With `decimals` places, or rounded to tens and up where that is negative. */
const rounded = (value: number, decimals: number): string => {
  if (decimals <= 0) {
    const step = 10 ** -decimals;

    return grouped(formatNumber(Math.round(value / step) * step + 0));
  }
  const fixed = value.toFixed(decimals);

  return (Number(fixed) === 0 ? (0).toFixed(decimals) : fixed).replace(
    ".",
    ",",
  );
};

const mostDecimals = (value: number): number =>
  value === 0
    ? VALUE_DIGITS
    : Math.max(VALUE_DIGITS - 1 - exponentOf(value), 0);

const size = (uncertainty: number, decimals: number): string => {
  if (uncertainty === 0) {
    return "0";
  }

  return uncertainty < 0.5 * 10 ** -decimals
    ? text.lessThan(rounded(10 ** -decimals, decimals))
    : rounded(uncertainty, decimals);
};

const openRange = (
  { low, high, lowOpen, highOpen }: Range,
  decimals: number,
): string => {
  const ends = [rounded(low, decimals), rounded(high, decimals)] as const;

  if (lowOpen && highOpen) {
    return text.rangeOrWider(...ends);
  }

  if (lowOpen || highOpen) {
    return lowOpen ? text.rangeUpTo(ends[1]) : text.rangeFrom(ends[0]);
  }

  return text.range(...ends);
};

const withRange = (value: number, range: Range): ShownValue => {
  const plus = range.high - value;
  const minus = value - range.low;
  const sides = [plus, minus].map(Math.abs).filter((side) => side > 0);
  const decimals = Math.min(
    sides.length === 0 ? mostDecimals(value) : decimalsOf(Math.min(...sides)),
    mostDecimals(value),
  );
  const shown = rounded(value, decimals);

  if (range.lowOpen || range.highOpen || plus < 0 || minus < 0) {
    return { value: shown, uncertainty: [openRange(range, decimals)] };
  }
  const [up, down] = [size(plus, decimals), size(minus, decimals)];

  return {
    value: shown,
    uncertainty:
      up === down ? [text.plusMinus(up)] : [text.plus(up), text.minus(down)],
  };
};

/** A value and its uncertainty, both cut to the digits the uncertainty leaves. */
export const shownWithUncertainty = (
  value: number,
  uncertainty: Uncertainty,
): ShownValue => {
  if (uncertainty.kind === "range") {
    return withRange(value, uncertainty);
  }
  const { error } = uncertainty;
  const decimals =
    error > 0
      ? Math.min(decimalsOf(error), mostDecimals(value))
      : mostDecimals(value);

  return {
    value: rounded(value, decimals),
    uncertainty: [text.plusMinus(size(error, decimals))],
  };
};

/** A fitted value whose uncertainty is not known. */
export const shownAlone = (value: number): string =>
  grouped(formatNumber(Number(value.toPrecision(4))));
