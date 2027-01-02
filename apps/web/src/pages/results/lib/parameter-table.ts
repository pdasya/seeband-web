import type { Selection } from "@entities/fit-model";
import {
  type engineReport,
  type FitState,
  fittedSlopeText,
  hasFittedValues,
  type resultRows,
  SESSION_STRINGS,
  shownAlone,
  type ShownValue,
  shownWithUncertainty,
  type uncertainties,
  type Uncertainty,
} from "@entities/session";

import { bandCount } from "./result-summary";

const { results: text } = SESSION_STRINGS;

type Row = ReturnType<typeof resultRows>[number];
type Engine = NonNullable<ReturnType<typeof engineReport>>;
type Spread = ReturnType<typeof uncertainties>;
type RangeSource = Extract<Uncertainty, { kind: "range" }>["source"];

const OFFSET = "band_offset_k";
const RANGE_SOURCES = ["seebeck", "seebeckAlone", "fit", "solutions"] as const;
/** The gap is what a reader looks for first. */
const FIRST: readonly string[] = [OFFSET, "band_gap"];

const isGap = ({ model, bandConfiguration }: Selection): boolean =>
  model === "dpb" && (bandConfiguration ?? "vb_cb") === "vb_cb";

/** What the mode or the user set for every fit goes under the table, not among what was found. */
const isAssumed = ({ status }: Row): boolean => status.kind === "fixed";

export const tableRows = (rows: readonly Row[]): Row[] => {
  const found = rows.filter((row) => !isAssumed(row));

  return [
    ...found.filter(({ name }) => FIRST.includes(name)),
    ...found.filter(({ name }) => !FIRST.includes(name)),
  ];
};

export const rowName = (row: Row, selection: Selection): string => {
  if (row.name === OFFSET && isGap(selection)) {
    return text.bandGapName;
  }

  return (
    (bandCount(selection) === 1 ? text.oneBandNames[row.name] : undefined) ??
    text.names[row.name] ??
    row.meaning
  );
};

/** The digits of a value the user entered are theirs; those of a fitted one end at its error. */
export const shownRow = (
  row: Row,
  uncertainty: Uncertainty | undefined,
): ShownValue & { unit: string } => {
  const unit = text.units[row.unit] ?? "";

  if (row.amount === null) {
    return { value: row.value || text.noValue, uncertainty: [], unit: "" };
  }

  if (uncertainty !== undefined) {
    return { ...shownWithUncertainty(row.amount, uncertainty), unit };
  }
  // Derived from values with errors of their own, so four digits would claim too much.
  const digits = row.status.kind === "derived" ? 2 : 4;
  const entered = row.status.kind === "held" || row.status.kind === "free";

  return {
    value: entered
      ? (row.value.split(" ")[0] ?? row.value)
      : shownAlone(row.amount, digits),
    uncertainty: [],
    unit,
  };
};

/**
 * One band whose n − p changes with T can give the same S as VB + CB, so Δ rests on n − p being
 * constant, which no fit tests.
 */
export const assumptions = (
  rows: readonly Row[],
  selection: Selection,
  fit: FitState,
): { text: string; meaning: string }[] => {
  const slope = fittedSlopeText(fit, selection);
  const fixed = rows
    .filter((row) => isAssumed(row) && row.value !== "")
    .map(({ name, symbol, value, meaning }) => ({
      name,
      text: text.assumed.value(symbol, value),
      meaning,
    }));
  const isSlope = ({ name }: { name: string }) => name === "band_offset_slope";
  const entered = fixed.find(isSlope)?.text;
  const first = slope ?? entered;

  return [
    ...(first === undefined
      ? []
      : [{ text: first, meaning: text.assumed.slopeAbout }]),
    ...(isGap(selection) && hasFittedValues(fit)
      ? [
          {
            text: text.assumed.netDoping,
            meaning: text.assumed.netDopingAbout,
          },
        ]
      : []),
    ...fixed.filter((row) => !isSlope(row)),
  ];
};

const rangeMeaning = (source: RangeSource, engine: Engine): string => {
  const { uncertaintyShort: short } = text;

  return source === "seebeck" && "hall" in engine.errors
    ? short.seebeckAndHall
    : short[source];
};

/** What the uncertainties in the table are, in a line; null where it shows none. */
export const uncertaintyLine = (
  rows: readonly Row[],
  spread: Spread,
  engine: Engine,
): string | null => {
  const shown = tableRows(rows).flatMap(({ name, symbol, status }) => {
    const uncertainty = spread.get(name);

    return uncertainty === undefined
      ? []
      : [{ name, symbol, status, uncertainty }];
  });
  const inRange = shown.filter(
    ({ uncertainty }) => uncertainty.kind === "range",
  );
  const withError = shown.filter(
    ({ uncertainty }) => uncertainty.kind === "error",
  );
  const ranges = RANGE_SOURCES.flatMap((source) => {
    const symbols = inRange
      .filter(
        ({ uncertainty }) =>
          uncertainty.kind === "range" && uncertainty.source === source,
      )
      .map(({ symbol }) => symbol);

    return symbols.length === 0
      ? []
      : [
          text.uncertaintyShort.range(
            text.engineTwoStepList(symbols),
            rangeMeaning(source, engine),
          ),
        ];
  });
  const conditional = new Set(engine.conditional_on ?? []);
  const held = inRange
    .filter(({ name }) => conditional.has(name))
    .map(({ symbol }) => symbol);
  const open = withError
    .filter(
      ({ status }) =>
        status.kind === "found" && status.status === "not_determined",
    )
    .map(({ symbol }) => symbol);
  const errors =
    ranges.length === 0
      ? text.uncertaintyShort.only
      : text.uncertaintyShort.rest(text.engineTwoStepList(held));
  const lines = [
    ...ranges,
    ...(withError.length === 0 ? [] : [errors]),
    ...(open.length === 0
      ? []
      : [text.uncertaintyShort.localOnly(text.engineTwoStepList(open))]),
  ];

  return lines.length === 0 ? null : lines.join(" ");
};
