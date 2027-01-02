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
/** The gap is what a reader looks for first. */
const FIRST: readonly string[] = [OFFSET, "band_gap"];

const isGap = ({ model, bandConfiguration }: Selection): boolean =>
  model === "dpb" && (bandConfiguration ?? "vb_cb") === "vb_cb";

/** What the mode or the user set for every fit goes under the table, not among what was found. */
export const isAssumed = ({ status }: Row): boolean => status.kind === "fixed";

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
  const entered = row.status.kind === "held" || row.status.kind === "free";

  return {
    value: entered
      ? (row.value.split(" ")[0] ?? row.value)
      : shownAlone(row.amount),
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
    ...(first === undefined ? [] : [{ text: first, meaning: "" }]),
    ...(isGap(selection) && hasFittedValues(fit)
      ? [{ text: text.assumed.netDoping, meaning: "" }]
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
  const shown = tableRows(rows).flatMap(({ name, symbol }) => {
    const uncertainty = spread.get(name);

    return uncertainty === undefined ? [] : [{ symbol, uncertainty }];
  });
  const symbolsOf = (source: RangeSource): string[] =>
    shown
      .filter(
        ({ uncertainty }) =>
          uncertainty.kind === "range" && uncertainty.source === source,
      )
      .map(({ symbol }) => symbol);
  const ranges = (
    ["seebeck", "seebeckAlone", "fit", "solutions"] as const
  ).flatMap((source) => {
    const symbols = symbolsOf(source);

    return symbols.length === 0
      ? []
      : [
          text.uncertaintyShort.range(
            text.engineTwoStepList(symbols),
            rangeMeaning(source, engine),
          ),
        ];
  });
  const hasErrors = shown.some(
    ({ uncertainty }) => uncertainty.kind === "error",
  );

  if (ranges.length === 0) {
    return hasErrors ? text.uncertaintyShort.only : null;
  }

  return [...ranges, ...(hasErrors ? [text.uncertaintyShort.rest] : [])].join(
    " ",
  );
};
