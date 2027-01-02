import { formatNumber, withDecimalComma } from "@shared/lib/numbers";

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
      /** What the value may do inside it: see `uncertaintyShort` in the strings. */
      source: "seebeck" | "seebeckAlone" | "fit" | "solutions";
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
/** As many as `toFixed` takes. */
const MAX_DECIMALS = 100;
/** How many times one side of a range is larger before the smaller no longer sets the digits. */
const UNEVEN = 10;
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

/** A minus as wide as the one of the ± column. */
const withMinus = (number: string): string => number.replace(/^-/, "−");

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

    return withMinus(
      grouped(formatNumber(Math.round(value / step) * step + 0)),
    );
  }
  const fixed = value.toFixed(Math.min(decimals, MAX_DECIMALS));

  return withMinus(
    grouped(
      withDecimalComma(Number(fixed) === 0 ? fixed.replace("-", "") : fixed),
    ),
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

/** A value keeps its first digit, however large its uncertainty: 4 ± 30, not 0 ± 30. */
const shownValue = (value: number, decimals: number): string =>
  rounded(
    value,
    value === 0 ? decimals : Math.max(decimals, -exponentOf(value)),
  );

/** An end keeps two digits of its own: 0,02 is not 0. */
const shownEnd = (end: number, decimals: number): string =>
  rounded(end, end === 0 ? decimals : Math.max(decimals, 1 - exponentOf(end)));

const rangeInWords = (
  { low, high, lowOpen, highOpen }: Range,
  decimals: number,
): string => {
  const ends = [shownEnd(low, decimals), shownEnd(high, decimals)] as const;

  if (lowOpen && highOpen) {
    return text.rangeOrWider(...ends);
  }

  if (lowOpen || highOpen) {
    return lowOpen ? text.rangeUpTo(ends[1]) : text.rangeFrom(ends[0]);
  }

  return text.range(...ends);
};

/** The smaller side sets the digits, unless it is far below the other. */
const decimalsOfSides = (plus: number, minus: number, value: number) => {
  const sides = [plus, minus].map(Math.abs).filter((side) => side > 0);

  if (sides.length === 0) {
    return mostDecimals(value);
  }
  const [least, most] = [Math.min(...sides), Math.max(...sides)];

  return Math.min(
    decimalsOf(most > UNEVEN * least ? most : least),
    mostDecimals(value),
  );
};

/** Whether rounding would make a range that ends short of 0 reach it: 3 − 3 for one from 0,02. */
const seemsToReachZero = (
  value: number,
  { low, high }: Range,
  decimals: number,
): boolean => {
  const round = (size: number) => Math.round(size * 10 ** decimals);

  return (
    (low > 0 && round(value - low) >= round(value)) ||
    (high < 0 && round(high - value) >= round(-value))
  );
};

const withRange = (value: number, range: Range): ShownValue => {
  const plus = range.high - value;
  const minus = value - range.low;
  const decimals = decimalsOfSides(plus, minus, value);
  const shown = shownValue(value, decimals);
  const inWords =
    range.lowOpen ||
    range.highOpen ||
    plus < 0 ||
    minus < 0 ||
    seemsToReachZero(value, range, decimals);

  if (inWords) {
    return { value: shown, uncertainty: [rangeInWords(range, decimals)] };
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
    value: shownValue(value, decimals),
    uncertainty: [text.plusMinus(size(error, decimals))],
  };
};

/** A fitted value whose uncertainty is not known. */
export const shownAlone = (value: number, digits: number): string =>
  withMinus(grouped(formatNumber(Number(value.toPrecision(digits)))));
