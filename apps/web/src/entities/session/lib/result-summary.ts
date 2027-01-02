import {
  compositionBands,
  coreToDisplay,
  FIT_MODEL_STRINGS,
  isComposition,
  offsetSlope,
  type ParameterSelection,
  parameterSymbol,
  parameterValues,
  type Selection,
  shownSlope,
  shownValue,
  visibleParameters,
} from "@entities/fit-model/@x/session";
import {
  loadedAs,
  MEASUREMENT_STRINGS,
} from "@entities/measurement/@x/session";
import { QUANTITIES, type Quantity, type Schema } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { formatNumber } from "@shared/lib/numbers";

import { SESSION_STRINGS } from "../config/strings";
import type { FitState, SessionState } from "../model/store";
import { quantityCurve } from "./chart-tabs";
import { notDeterminedNote } from "./open-reason";

const { fit: text } = SESSION_STRINGS;
const { parameters: parameterText, explicitDpb: slopeText } = FIT_MODEL_STRINGS;

type IssueDescription = Schema<"FitModeResponse">["known_issues"][number];
export type IssueSeverity = IssueDescription["severity"];

export const fitIterations = (fit: FitState): number | null => {
  switch (fit.status) {
    case "running":
    case "stopped":
      return fit.iteration;
    case "done":
      return fit.result.iterations ?? null;
    default:
      return null;
  }
};

type StoppedFit = Extract<FitState, { status: "stopped" }>;
type DoneFit = Extract<FitState, { status: "done" }>;

// An engine fit keeps its best iteration so far (`bestSoFar`), another its last values.
const stoppedNote = (fit: StoppedFit): string => {
  if (fit.lastParameters === null) {
    return text.endNotes.stoppedAtStart;
  }

  // The range of a band layout is checked once the fit has its answer.
  if (fit.lastStart?.startsWith("range ") === true) {
    return text.endNotes.stoppedInRangeCheck;
  }

  return fit.kept === undefined
    ? text.endNotes.stopped
    : text.endNotes.stoppedBest;
};

const doneNote = (
  fit: DoneFit,
  mode: Schema<"FitModeResponse"> | null,
): string | null => {
  switch (fit.result.status) {
    case "stalled":
      return text.diagnostics.stalled;
    case "iteration_limit":
      return text.endNotes.iterationLimit(mode?.max_iterations ?? null);
    case "not_determined":
      return notDeterminedNote(fit.result, mode);
    case "budget_reached":
      return text.endNotes.budgetReached;
    case "stopped":
      return text.endNotes.stopped;
    case "failed":
      return text.endNotes.failed;
    default:
      return null;
  }
};

export const fitEndNote = (
  fit: FitState,
  mode: Schema<"FitModeResponse"> | null,
): string | null => {
  if (fit.status === "failed") {
    return text.endNotes.failed;
  }

  if (fit.status === "stopped") {
    return stoppedNote(fit);
  }

  return fit.status === "done" ? doneNote(fit, mode) : null;
};

/** ρ from a σ file is named ρ = 1/σ, as its RMSE compares with 1/σ, not what was loaded (D31). */
export const rmseSymbol = (
  quantity: Quantity,
  data: SessionState["data"],
): string =>
  loadedAs(quantity, data[quantity]) === "conductivity"
    ? MEASUREMENT_STRINGS.data.inverseSigma
    : SHARED_STRINGS.data.quantities[quantity].symbol;

export const rmseText = (rmse: {
  value: number | null;
  unit: string;
}): string => {
  if (rmse.value === null) {
    return text.rmseNotFinite;
  }
  const units: Record<string, string> = text.rmseUnits;
  const value = formatNumber(Number(rmse.value.toPrecision(4)));

  return `${value} ${units[rmse.unit] ?? rmse.unit}`;
};

export interface ParameterRow {
  name: string;
  symbol: string;
  value: string;
  /** The value in `unit`, with all its digits; null where the row is no single number. */
  amount: number | null;
  /** As the API names a display unit. */
  unit: string;
  bounds: string;
  atBound: boolean;
  status: ParameterStatus;
}

const withUnit = (value: number, unit: string): string => {
  const units: Record<string, string> = text.valueUnits;
  const shown = units[unit];

  return shown === undefined
    ? formatNumber(value)
    : `${formatNumber(value)} ${shown}`;
};

/** The row of dΔ/dT, which the user sets and no fit finds. */
const OFFSET_SLOPE = "band_offset_slope";
/** The row of the derived DOS mass of all N₁ valleys of band 1. */
const DOS_MASS = "dos_mass_1";
/** The row of the derived chemical potential at 0 K. */
const LEVEL_AT_0_K = "derived_mu_0_k";
const LEVEL = "mu_300_k";
// The single-valley masses of band 1 the server derives it from, as `dos_mass.py` names them.
const SINGLE_VALLEY_MASSES = ["m1", "b1.mass_me"];
const NOT_FOUND: readonly FoundStatus[] = [
  // A mass at its bound was set by the bound, not by the data.
  "at_bound",
  "fixed",
  "held",
  "not_assessed",
  "not_determined",
];

const dosMassValleys = (
  selection:
    Partial<Pick<Selection, "model" | "band1Degeneracy" | "bands">> | undefined,
): number | null => {
  if (selection === undefined) {
    return null;
  }
  const { model = null, bands } = selection;

  if (isComposition({ model })) {
    return (
      compositionBands({ model, ...(bands && { bands }) })[0]?.valleys ?? 1
    );
  }

  return selection.band1Degeneracy ?? null;
};

type ModeParameter = Schema<"FitModeResponse">["parameters"][number];
type RowSelection = ParameterSelection &
  Partial<
    Pick<
      Selection,
      "model" | "band1Degeneracy" | "bands" | "bandOffsetSlopeEvPerK"
    >
  >;

interface RowContext {
  values: Readonly<Record<string, number>>;
  fit: FitState;
  atBounds: readonly string[];
  usedBounds: Readonly<Record<string, Schema<"BoundsInput">>> | undefined;
  custom: Readonly<Record<string, Schema<"BoundsInput">>> | undefined;
  held: readonly string[];
}

const boundsText = (
  parameter: ModeParameter,
  bounds: Schema<"BoundsInput"> | null | undefined,
  held: readonly string[],
): string => {
  const inDisplay = (core: number) =>
    formatNumber(shownValue(parameter, coreToDisplay(parameter, core)));

  if (parameter.role === "fixed") {
    return parameterText.fixed;
  }

  if (held.includes(parameter.name)) {
    return parameterText.held;
  }

  return bounds === undefined || bounds === null
    ? text.noBounds
    : text.boundsRange(inDisplay(bounds.lower), inDisplay(bounds.upper));
};

const rowStatus = (
  { name, role }: ModeParameter,
  fit: FitState,
  held: readonly string[],
): ParameterStatus => {
  if (role === "fixed") {
    return { kind: "fixed" };
  }

  return held.includes(name) ? { kind: "held" } : foundStatus(fit, name);
};

/** A fit converted from E_F has no bounds of μ where E_F's have no counterpart. */
const ranWithoutBounds = (name: string, { usedBounds, held }: RowContext) =>
  name === LEVEL &&
  usedBounds !== undefined &&
  usedBounds[LEVEL] === undefined &&
  !held.includes(LEVEL);

const parameterRow = (
  parameter: ModeParameter,
  context: RowContext,
): ParameterRow => {
  const { name, display_unit: unit } = parameter;
  // After a fit, the bounds it ran within, as its answer says; before, those it would use.
  const bounds =
    context.usedBounds?.[name] ??
    context.custom?.[name] ??
    parameter.fit_bounds;
  const amount = coreToDisplay(
    parameter,
    context.values[name] ?? parameter.core_range.default,
  );

  return {
    name,
    symbol: parameterSymbol(name),
    value: withUnit(shownValue(parameter, amount), unit),
    amount,
    unit,
    bounds: ranWithoutBounds(name, context)
      ? "—"
      : boundsText(parameter, bounds, context.held),
    atBound: context.atBounds.includes(name),
    status: rowStatus(parameter, context.fit, context.held),
  };
};

const slopeValue = (evPerK: number): string =>
  `${shownSlope(evPerK)} ${slopeText.slopeUnit}`;

/** dΔ/dT the fit ran with, in eV/K; null where its result, as an older one, does not say. */
const fittedSlope = (fit: FitState): number | null =>
  fit.status === "done"
    ? (fit.result.accepted?.band_offset_slope_ev_per_k ?? null)
    : null;

/** The slope Δ and m₂/m₁ of a DPB fit rest on, 0 included, as "dΔ/dT = …". */
export const fittedSlopeText = (
  fit: FitState,
  { model }: Pick<Selection, "model">,
): string | null => {
  const slope = model === "dpb" ? fittedSlope(fit) : null;

  return slope === null
    ? null
    : `${slopeText.slopeSymbol} = ${slope === 0 ? "0" : slopeValue(slope)}`;
};

/** Left out at 0, the constant offset, as the panel leaves it out. */
const slopeRow = (
  selection: RowSelection | undefined,
  fit: FitState,
): ParameterRow | null => {
  const entered = offsetSlope({ model: null, ...selection });
  const slope =
    selection?.model === "dpb" ? (fittedSlope(fit) ?? entered) : entered;

  return slope === 0
    ? null
    : {
        name: OFFSET_SLOPE,
        symbol: slopeText.slopeSymbol,
        value: slopeValue(slope),
        amount: null,
        unit: "",
        bounds: parameterText.fixed,
        atBound: false,
        status: { kind: "fixed" },
      };
};

// The DOS mass of all N₁ valleys, which the server derives from m₁. With one valley it is m₁.
// Only a mass the fit found gives a result: one the mode sets, the user holds, or a failed or
// undetermined fit leaves is the value entered, and one at its bound the bound's, not a result.
const dosMassRow = (
  rows: readonly ParameterRow[],
  fit: FitState,
  selection: RowSelection | undefined,
): ParameterRow | null => {
  const dosMass =
    fit.status === "done" ? fit.result.derived?.dos_mass_1_me : undefined;
  const valleys = dosMassValleys(selection);
  const mass = rows.find((row) => SINGLE_VALLEY_MASSES.includes(row.name));
  const massFound =
    mass?.status.kind === "found" &&
    !NOT_FOUND.includes(mass.status.status) &&
    !mass.atBound;

  return dosMass !== undefined && valleys !== 1 && massFound
    ? {
        name: DOS_MASS,
        symbol: text.dosMassSymbol,
        value: withUnit(dosMass, "m_e"),
        amount: dosMass,
        unit: "m_e",
        bounds: "",
        atBound: false,
        status: { kind: "derived" },
      }
    : null;
};

// μ at 0 K of a fit filled by μ at 300 K. A held μ is the value entered, but the bands around it
// were fitted, so the level is still a result.
const levelRow = (
  mode: Schema<"FitModeResponse">,
  fit: FitState,
): ParameterRow | null => {
  const level = fit.status === "done" ? fit.result.derived_mu_0_k : undefined;
  const parameter = mode.parameters.find(({ name }) => name === LEVEL);

  if (level === undefined || level === null || parameter === undefined) {
    return null;
  }

  const amount = coreToDisplay(parameter, level);
  const unit = parameter.display_unit;

  return {
    name: LEVEL_AT_0_K,
    symbol: text.levelSymbol,
    value: withUnit(shownValue(parameter, amount), unit),
    amount,
    unit,
    bounds: "",
    atBound: false,
    status: { kind: "derived" },
  };
};

export const parameterRows = ({
  mode,
  scattering,
  saved,
  fit,
  custom,
  held = [],
  selection,
}: {
  mode: Schema<"FitModeResponse">;
  scattering: string | null;
  saved: Readonly<Record<string, number>> | undefined;
  fit: FitState;
  custom?: Readonly<Record<string, Schema<"BoundsInput">>> | undefined;
  held?: readonly string[] | undefined;
  selection?: RowSelection | undefined;
}): ParameterRow[] => {
  const context: RowContext = {
    values: parameterValues(mode, saved, { ...selection, scattering }),
    fit,
    // A failed fit has fitted nothing, so it has reached no bound.
    atBounds:
      fit.status === "done" && fit.result.status !== "failed"
        ? fit.result.at_bounds
        : [],
    usedBounds: fit.status === "done" ? fit.result.accepted?.bounds : undefined,
    custom,
    held,
  };
  const rows = visibleParameters(mode, scattering).map((parameter) =>
    parameterRow(parameter, context),
  );
  const more = [
    slopeRow(selection, fit),
    levelRow(mode, fit),
    dosMassRow(rows, fit, selection),
  ];

  return [...rows, ...more.filter((row) => row !== null)];
};

export const hasFittedValues = (fit: FitState): boolean => {
  switch (fit.status) {
    case "done":
      return fit.result.status !== "failed";
    case "stopped":
      return fit.lastParameters !== null;
    default:
      return false;
  }
};

export type FoundStatus = Schema<"FitResponse">["parameter_status"][string];

/**
 * `not_assessed` for a fit stopped here; `free` before any fit or after a failed one, as the values
 * are then the user's.
 */
export const foundStatus = (
  fit: FitState,
  name: string,
):
  | { kind: "found"; status: FoundStatus }
  | { kind: "free"; afterFailure: boolean } => {
  if (!hasFittedValues(fit)) {
    const failed =
      fit.status === "failed" ||
      (fit.status === "done" && fit.result.status === "failed");

    return { kind: "free", afterFailure: failed };
  }
  // An older server, or a stub, may send none: then nothing is assessed, not all estimated.
  const statuses: Readonly<Record<string, FoundStatus>> | undefined =
    fit.status === "done" ? fit.result.parameter_status : undefined;
  const status = statuses?.[name];

  return { kind: "found", status: status ?? "not_assessed" };
};

export type ParameterStatus =
  | { kind: "found"; status: FoundStatus }
  | { kind: "free"; afterFailure: boolean }
  | { kind: "fixed" }
  | { kind: "held" }
  | { kind: "needs"; quantities: Quantity[] }
  | { kind: "derived" };

export interface ResultRow extends ParameterRow {
  meaning: string;
}

const foundParameters = (
  other: Schema<"FitModeResponse">,
  scattering: string | null,
): Schema<"FitModeResponse">["parameters"] =>
  scattering === null
    ? other.parameters.filter(
        (parameter) =>
          parameter.scattering.length === 0 ||
          other.scattering.every((id) => parameter.scattering.includes(id)),
      )
    : visibleParameters(other, scattering);

/** Parameters another mode of the model finds with more data, and the fewest quantities it needs. */
const neededParameters = (
  model: Schema<"ModelResponse">,
  mode: Schema<"FitModeResponse">,
  scattering: string | null,
): Map<string, { meaning: string; quantities: Quantity[] }> => {
  const inUse = visibleParameters(mode, scattering);
  const needed = new Map<string, { meaning: string; quantities: Quantity[] }>();
  for (const other of model.fit_modes) {
    // A mode that cannot run finds nothing, so it is no reason to load more data.
    if (
      other.disabled ||
      !mode.quantities.every((quantity) => other.quantities.includes(quantity))
    ) {
      continue;
    }
    const more = other.quantities.filter(
      (quantity) => !mode.quantities.includes(quantity),
    );
    for (const parameter of foundParameters(other, scattering)) {
      const known = needed.get(parameter.name);

      if (
        more.length > 0 &&
        !inUse.some(({ name }) => name === parameter.name) &&
        (known === undefined || more.length < known.quantities.length)
      ) {
        needed.set(parameter.name, {
          meaning: parameter.meaning,
          quantities: more,
        });
      }
    }
  }

  return needed;
};

const degeneracyRows = (
  mode: Schema<"FitModeResponse">,
  selection: Pick<Selection, "band1Degeneracy" | "band2Degeneracy">,
): ResultRow[] =>
  mode.degeneracy !== null && mode.degeneracy !== undefined
    ? [
        {
          name: "degeneracy",
          symbol: text.degeneracySymbol,
          meaning: text.degeneracyMeaning,
          value: `${formatNumber(selection.band1Degeneracy)}, ${formatNumber(selection.band2Degeneracy)}`,
          amount: null,
          unit: "",
          bounds: "",
          atBound: false,
          status: { kind: "fixed" },
        },
      ]
    : [];

export const resultRows = ({
  model,
  mode,
  selection,
  saved,
  fit,
  custom,
  held = [],
}: {
  model: Schema<"ModelResponse">;
  mode: Schema<"FitModeResponse">;
  selection: Pick<
    Selection,
    | "scattering"
    | "band1Degeneracy"
    | "band2Degeneracy"
    | "model"
    | "bands"
    | "bandOffsetSlopeEvPerK"
  > &
    ParameterSelection;
  saved: Readonly<Record<string, number>> | undefined;
  fit: FitState;
  custom?: Readonly<Record<string, Schema<"BoundsInput">>> | undefined;
  held?: readonly string[] | undefined;
}): ResultRow[] => {
  const { scattering } = selection;
  const inUse = visibleParameters(mode, scattering);
  const valleysOf = dosMassValleys(selection);
  const ownMeanings: Record<string, string | undefined> = {
    [DOS_MASS]: text.dosMassMeaning(
      valleysOf === null ? null : formatNumber(valleysOf),
    ),
    [OFFSET_SLOPE]: slopeText.slopeMeaning,
    [LEVEL_AT_0_K]: text.levelMeaning,
  };
  const rows: ResultRow[] = parameterRows({
    mode,
    scattering,
    saved,
    fit,
    custom,
    held,
    selection,
  }).map((row, at) => {
    const kept = row.status.kind === "fixed" || row.status.kind === "held";

    return {
      ...row,
      meaning: ownMeanings[row.name] ?? inUse[at]?.meaning ?? "",
      bounds: kept ? "" : row.bounds,
    };
  });
  const needed = [...neededParameters(model, mode, scattering)].map(
    ([name, { meaning, quantities }]): ResultRow => ({
      name,
      symbol: parameterSymbol(name),
      meaning,
      value: "",
      amount: null,
      unit: "",
      bounds: "",
      atBound: false,
      status: { kind: "needs", quantities },
    }),
  );

  return [...rows, ...degeneracyRows(mode, selection), ...needed];
};

export interface ResultIssue {
  id: string;
  text: string;
  severity: IssueSeverity;
  quantities: readonly Quantity[];
  place: "curves" | "fit";
}

const issueText = (id: string, description?: IssueDescription): string => {
  const known: Record<string, string> = text.knownIssueTexts;

  return (
    known[description?.message_key ?? `known_issue.${id}`] ??
    text.knownIssueOther
  );
};

const quantitiesOf = (
  description: IssueDescription | undefined,
): Quantity[] => {
  if (!description?.curve_kinds.includes("measured")) {
    return [];
  }
  const { columns } = description;

  return QUANTITIES.filter(
    (quantity) =>
      columns.length === 0 || columns.includes(quantityCurve(quantity)),
  );
};

/** Curves from a fit carry that fit's errors too, so this takes the flags of both, each once. */
export const resultIssues = (
  mode: Schema<"FitModeResponse"> | undefined,
  flags: {
    fit: readonly string[];
    measured: readonly string[];
    derived: readonly string[];
  },
): ResultIssue[] => {
  const ids = [...new Set([...flags.fit, ...flags.measured, ...flags.derived])];

  return ids.map((id) => {
    const description = mode?.known_issues.find((issue) => issue.id === id);
    const onMeasured = flags.fit.includes(id) || flags.measured.includes(id);
    const quantities = onMeasured ? quantitiesOf(description) : [];

    return {
      id,
      text: issueText(id, description),
      severity: description?.severity ?? "unreliable",
      quantities,
      place:
        quantities.length === 0 && flags.fit.includes(id) ? "fit" : "curves",
    };
  });
};

export const quantityMark = (
  issues: readonly ResultIssue[],
  quantity: Quantity,
): IssueSeverity | null => {
  const on = issues.filter(({ quantities }) => quantities.includes(quantity));

  if (on.length === 0) {
    return null;
  }

  return on.some(({ severity }) => severity === "caution") &&
    on.every(({ severity }) => severity === "caution")
    ? "caution"
    : "unreliable";
};
