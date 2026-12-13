import { formatNumber } from "@/lib/numbers";
import { compositionBands, isComposition } from "@/model/composition";
import { quantityCurve } from "@/model/chartTabs";
import {
  coreToDisplay,
  type FitBounds,
  type ParameterSelection,
  parameterSymbol,
  parameterValues,
  shownValue,
  visibleParameters,
} from "@/model/parameters";
import type { FitModeDescription, ModelDescription } from "@/model/selection";
import {
  loadedAs,
  QUANTITIES,
  type FitResult,
  type FitState,
  type Quantity,
  type Selection,
  type SessionState,
} from "@/session/store";
import { STRINGS } from "@/strings";

const { fit: text, parameters: parameterText } = STRINGS;

type IssueDescription = FitModeDescription["known_issues"][number];
export type IssueSeverity = IssueDescription["severity"];

/** The iteration a fit is at or ended on. A single-pass mode must not show it. */
export function fitIterations(fit: FitState): number | null {
  switch (fit.status) {
    case "running":
    case "stopped":
      return fit.iteration;
    case "done":
      return fit.result.iterations ?? null;
    default:
      return null;
  }
}

/** What the values on screen are, when a fit ended without converging. */
export function fitEndNote(
  fit: FitState,
  maxIterations: number | null,
): string | null {
  if (fit.status === "failed") {
    return text.endNotes.failed;
  }
  if (fit.status === "stopped") {
    // An engine fit keeps its best iteration so far (`bestSoFar`), another its last values.
    return fit.lastParameters === null
      ? text.endNotes.stoppedAtStart
      : fit.kept === undefined
        ? text.endNotes.stopped
        : text.endNotes.stoppedBest;
  }
  if (fit.status !== "done") {
    return null;
  }
  switch (fit.result.status) {
    case "stalled":
      return text.diagnostics.stalled;
    case "iteration_limit":
      return text.endNotes.iterationLimit(maxIterations);
    case "not_determined":
      return text.endNotes.notDetermined;
    case "budget_reached":
      return text.endNotes.budgetReached;
    case "stopped":
      return text.endNotes.stopped;
    case "failed":
      return text.endNotes.failed;
    default:
      return null;
  }
}

/**
 * What an RMSE of a quantity is named with. ρ from a σ file is ρ = 1/σ, as its RMSE compares the
 * curve with 1/σ, not with what was loaded (D31).
 */
export function rmseSymbol(
  quantity: Quantity,
  data: SessionState["data"],
): string {
  return loadedAs(quantity, data[quantity]) === "conductivity"
    ? STRINGS.data.inverseSigma
    : STRINGS.data.quantities[quantity].symbol;
}

/** An RMSE as the panels show it, with the unit the user reads. */
export function rmseText(rmse: { value: number | null; unit: string }): string {
  if (rmse.value === null) {
    return text.rmseNotFinite;
  }
  const units: Record<string, string> = text.rmseUnits;
  const value = formatNumber(Number(rmse.value.toPrecision(4)));
  return `${value} ${units[rmse.unit] ?? rmse.unit}`;
}

export interface ParameterRow {
  name: string;
  symbol: string;
  value: string;
  bounds: string;
  atBound: boolean;
  status: ParameterStatus;
}

function withUnit(value: number, unit: string): string {
  const units: Record<string, string> = text.valueUnits;
  const shown = units[unit];
  return shown === undefined
    ? formatNumber(value)
    : `${formatNumber(value)} ${shown}`;
}

/** The row of the derived DOS mass of all N₁ valleys of band 1. */
export const DOS_MASS = "dos_mass_1";
// The single-valley masses of band 1 the server derives it from, as `dos_mass.py` names them.
const SINGLE_VALLEY_MASSES = ["m1", "b1.mass_me"];
// How a fit may report a mass that it did not find.
const NOT_FOUND: readonly FoundStatus[] = [
  // A mass at its bound was set by the bound, not by the data.
  "at_bound",
  "fixed",
  "held",
  "not_assessed",
  "not_determined",
];

/** N₁ of the session: band 1's of a band composition, else the two-band count, or null if not known. */
function dosMassValleys(
  selection:
    Partial<Pick<Selection, "model" | "band1Degeneracy" | "bands">> | undefined,
): number | null {
  if (selection === undefined) return null;
  const { model = null, bands } = selection;
  if (isComposition({ model })) {
    return (
      compositionBands({ model, ...(bands && { bands }) })[0]?.valleys ?? 1
    );
  }
  return selection.band1Degeneracy ?? null;
}

/** The parameters in use, as they are on screen, in the units the user sees. */
export function parameterRows(
  mode: FitModeDescription,
  scattering: string | null,
  saved: Readonly<Record<string, number>> | undefined,
  fit: FitState,
  custom?: Readonly<Record<string, FitBounds>>,
  /** Fitted parameters the fit kept at their values, which no bound sets. */
  held: readonly string[] = [],
  selection?: ParameterSelection &
    Partial<Pick<Selection, "model" | "band1Degeneracy" | "bands">>,
): ParameterRow[] {
  const values = parameterValues(mode, saved, { ...selection, scattering });
  // A failed fit has fitted nothing, so it has reached no bound.
  const atBounds =
    fit.status === "done" && fit.result.status !== "failed"
      ? fit.result.at_bounds
      : [];
  const usedBounds =
    fit.status === "done" ? fit.result.accepted?.bounds : undefined;
  const rows: ParameterRow[] = visibleParameters(mode, scattering).map(
    (parameter) => {
      const { name, role, display_unit: unit } = parameter;
      // After a fit, the bounds it ran within, as its answer says; before, those it would use.
      const bounds =
        usedBounds?.[name] ?? custom?.[name] ?? parameter.fit_bounds;
      const value = values[name] ?? parameter.core_range.default;
      const inDisplay = (core: number) => coreToDisplay(parameter, core);
      return {
        name,
        symbol: parameterSymbol(name),
        value: withUnit(shownValue(parameter, inDisplay(value)), unit),
        bounds:
          role === "fixed"
            ? parameterText.fixed
            : held.includes(name)
              ? parameterText.held
              : bounds === undefined || bounds === null
                ? text.noBounds
                : text.boundsRange(
                    formatNumber(
                      shownValue(parameter, inDisplay(bounds.lower)),
                    ),
                    formatNumber(
                      shownValue(parameter, inDisplay(bounds.upper)),
                    ),
                  ),
        atBound: atBounds.includes(name),
        status:
          role === "fixed"
            ? { kind: "fixed" }
            : held.includes(name)
              ? { kind: "held" }
              : foundStatus(fit, name),
      };
    },
  );
  // The DOS mass of all N₁ valleys, which the server derives from m₁. With one valley it is m₁.
  // Only a mass the fit found gives a result: one the mode sets, the user holds, or a failed or
  // undetermined fit leaves is the value entered, and one at its bound the bound's, not a result.
  const dosMass =
    fit.status === "done" ? fit.result.derived?.dos_mass_1_me : undefined;
  const valleys = dosMassValleys(selection);
  const mass = rows.find((row) => SINGLE_VALLEY_MASSES.includes(row.name));
  const massFound =
    mass?.status.kind === "found" &&
    !NOT_FOUND.includes(mass.status.status) &&
    !mass.atBound;
  if (dosMass !== undefined && valleys !== 1 && massFound) {
    rows.push({
      name: DOS_MASS,
      symbol: text.dosMassSymbol,
      value: withUnit(dosMass, "m_e"),
      bounds: "",
      atBound: false,
      status: { kind: "derived" },
    });
  }
  return rows;
}

/** Whether the values on screen came from a fit, so that a summary of it can be shown. */
export function hasFittedValues(fit: FitState): boolean {
  switch (fit.status) {
    case "done":
      return fit.result.status !== "failed";
    case "stopped":
      return fit.lastParameters !== null;
    default:
      return false;
  }
}

/** How the server says a fit found a parameter, see `FitResponse.parameter_status`. */
export type FoundStatus = FitResult["parameter_status"][string];

/**
 * How a fit found a parameter the mode fits, as its result says, or `not_assessed` for the values
 * of a fit stopped here, which came with no result. `free` before any fit, or after one that
 * failed, as the values are then the user's.
 */
export function foundStatus(
  fit: FitState,
  name: string,
):
  | { kind: "found"; status: FoundStatus }
  | { kind: "free"; afterFailure: boolean } {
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
}

/**
 * Found by a fit, as `foundStatus` says, fixed by the mode, held at its value by the user, or
 * known only with data that this fit mode does not use.
 */
export type ParameterStatus =
  | { kind: "found"; status: FoundStatus }
  | { kind: "free"; afterFailure: boolean }
  | { kind: "fixed" }
  | { kind: "held" }
  | { kind: "needs"; quantities: Quantity[] }
  | { kind: "derived" };

export interface ResultRow {
  name: string;
  symbol: string;
  meaning: string;
  /** Empty while the parameter needs other data. */
  value: string;
  /** Empty when nothing bounds it: it is not fitted, or needs other data. */
  bounds: string;
  atBound: boolean;
  status: ParameterStatus;
}

/**
 * The parameters of a summary. On top of those in use, the band degeneracies, and each parameter
 * that another fit mode of the model finds with more data, as one that needs those data.
 */
export function resultRows(
  model: ModelDescription,
  mode: FitModeDescription,
  selection: Pick<
    Selection,
    "scattering" | "band1Degeneracy" | "band2Degeneracy" | "model" | "bands"
  > &
    ParameterSelection,
  saved: Readonly<Record<string, number>> | undefined,
  fit: FitState,
  custom?: Readonly<Record<string, FitBounds>>,
  held: readonly string[] = [],
): ResultRow[] {
  const { scattering } = selection;
  const inUse = visibleParameters(mode, scattering);
  const valleysOf = dosMassValleys(selection);
  const rows: ResultRow[] = parameterRows(
    mode,
    scattering,
    saved,
    fit,
    custom,
    held,
    selection,
  ).map((row, at) => {
    const parameter = inUse[at];
    const kept = row.status.kind === "fixed" || row.status.kind === "held";
    return {
      ...row,
      meaning:
        row.name === DOS_MASS
          ? text.dosMassMeaning(
              valleysOf === null ? null : formatNumber(valleysOf),
            )
          : (parameter?.meaning ?? ""),
      // The status says it is not fitted, so its bounds are left empty.
      bounds: kept ? "" : row.bounds,
    };
  });
  if (mode.degeneracy !== null && mode.degeneracy !== undefined) {
    rows.push({
      name: "degeneracy",
      symbol: text.degeneracySymbol,
      meaning: text.degeneracyMeaning,
      value: `${formatNumber(selection.band1Degeneracy)}, ${formatNumber(selection.band2Degeneracy)}`,
      bounds: "",
      atBound: false,
      status: { kind: "fixed" },
    });
  }
  // From the mode that needs the fewest data on top of these.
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
    // With no scattering here, only what the other mode has whatever its scattering.
    const found =
      scattering === null
        ? other.parameters.filter(
            (parameter) =>
              parameter.scattering.length === 0 ||
              other.scattering.every((id) => parameter.scattering.includes(id)),
          )
        : visibleParameters(other, scattering);
    for (const parameter of found) {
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
  for (const [name, { meaning, quantities }] of needed) {
    rows.push({
      name,
      symbol: parameterSymbol(name),
      meaning,
      value: "",
      bounds: "",
      atBound: false,
      status: { kind: "needs", quantities },
    });
  }
  return rows;
}

export interface ResultIssue {
  id: string;
  text: string;
  severity: IssueSeverity;
  /** The measured quantities whose values it changes, so whose RMSE it changes. */
  quantities: readonly Quantity[];
  /** Beside the numbers it is about: the RMSE and curves, or the fitted values. */
  place: "curves" | "fit";
}

function issueText(id: string, description?: IssueDescription): string {
  const known: Record<string, string> = text.knownIssueTexts;
  return (
    known[description?.message_key ?? `known_issue.${id}`] ??
    text.knownIssueOther
  );
}

function quantitiesOf(description: IssueDescription | undefined): Quantity[] {
  if (!description?.curve_kinds.includes("measured")) {
    return [];
  }
  const { columns } = description;
  return QUANTITIES.filter(
    (quantity) =>
      columns.length === 0 || columns.includes(quantityCurve(quantity)),
  );
}

/**
 * Everything known to be wrong with what is on screen. Curves from a fit carry that fit's errors
 * too, so this takes the flags of both, and each comes once.
 */
export function resultIssues(
  mode: FitModeDescription | undefined,
  flags: {
    fit: readonly string[];
    measured: readonly string[];
    derived: readonly string[];
  },
): ResultIssue[] {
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
}

/** The worst of the issues on one quantity, or null if it has none. */
export function quantityMark(
  issues: readonly ResultIssue[],
  quantity: Quantity,
): IssueSeverity | null {
  const on = issues.filter(({ quantities }) => quantities.includes(quantity));
  if (on.length === 0) {
    return null;
  }
  return on.some(({ severity }) => severity === "caution") &&
    on.every(({ severity }) => severity === "caution")
    ? "caution"
    : "unreliable";
}
