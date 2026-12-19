import type { components } from "@seeband/api-client";

import { formatNumber } from "@/lib/numbers";
import { searchedBand } from "@/model/nestedBands";
import {
  coreToDisplay,
  parameterSymbol,
  visibleParameters,
} from "@/model/parameters";
import type { FitModeDescription } from "@/model/selection";
import type { FitRun, FitState } from "@/session/store";
import { STRINGS } from "@/strings";

export type EngineReport = components["schemas"]["EngineReport"];
export type StatedErrorChi2 = components["schemas"]["StatedErrorChi2"];
type ProfileRange = components["schemas"]["ProfileRange"];
type AlternativeStatus =
  "refined" | "stalled" | "cut_short" | "not_refined" | "exact_twin";

// χ²/dof this far from 1 reads as smaller or larger than the stated errors. A reading, not a test:
// the errors are stated, not this sample's noise.
const CHI2_LOW = 0.5;
const CHI2_HIGH = 2;

const text = STRINGS.results.engine;

/** What the shared fit engine reported about a finished fit, or null for any other result. */
export function engineReport(fit: FitState): EngineReport | null {
  if (fit.status !== "done" || fit.result.status === "failed") {
    return null;
  }
  return fit.result.diagnostics?.engine ?? null;
}

/** A number in the units the user sees, to four significant digits. */
function shown(value: number): string {
  return formatNumber(Number(value.toPrecision(4)));
}

/** A text in the unit the user sees, as the value beside it has it. */
function withUnit(value: string, unit: string): string {
  const units: Record<string, string> = STRINGS.fit.valueUnits;
  const shownUnit = units[unit];
  return shownUnit === undefined ? value : `${value} ${shownUnit}`;
}

/**
 * χ² under the documented errors of a finished verified fit, which minimised its own stage
 * objectives, or null for an engine fit, which reports its own, and for any other result.
 */
export function statedErrorChi2(fit: FitState): StatedErrorChi2 | null {
  if (fit.status !== "done" || fit.result.status === "failed") {
    return null;
  }
  const diagnostics = fit.result.diagnostics;
  if (!diagnostics || diagnostics.engine) {
    return null;
  }
  return diagnostics.stated_errors ?? null;
}

/** The documented errors a verified fit's χ² is under, as "5 % S, 5 % ρ, 10 % R_H". */
function errorsText(report: StatedErrorChi2): string {
  const symbol = (quantity: string) =>
    text.quantitySymbols[quantity] ?? quantity;
  const errors = Object.entries(report.errors)
    .map(([quantity, value]) =>
      text.quantityError(
        formatNumber(Number((value * 100).toPrecision(3))),
        symbol(quantity),
      ),
    )
    .join(", ");
  const left = report.left_out ?? [];
  return left.length === 0
    ? errors
    : `${errors}; ${text.leftOut(left.map(symbol).join(", "))}`;
}

/**
 * χ²/dof as the tile shows it, with what it says about the stated errors. A verified fit's
 * `stated` χ² also says which errors those are and that the fit did not minimise it, so a large
 * value can also mean the fit stopped away from its minimum.
 */
export function reducedChi2(
  report: EngineReport | StatedErrorChi2,
  stated = false,
): {
  value: string;
  detail: string;
} {
  const chi2 = shown(report.chi2);
  const errors = stated ? errorsText(report as StatedErrorChi2) : "";
  if (report.reduced_chi2 === null || report.reduced_chi2 === undefined) {
    return {
      value: STRINGS.results.noValue,
      detail: stated ? text.chi2VerifiedNoDof(chi2, errors) : text.noDof(chi2),
    };
  }
  const reduced = report.reduced_chi2;
  const reading =
    reduced < CHI2_LOW
      ? text.chi2Below
      : reduced > CHI2_HIGH
        ? stated
          ? text.chi2AboveVerified
          : text.chi2Above
        : text.chi2Near;
  return {
    value: formatNumber(Number(reduced.toPrecision(2))),
    detail: stated
      ? text.chi2VerifiedDetail(chi2, report.dof, errors, reading)
      : text.chi2Detail(chi2, report.dof, reading),
  };
}

/**
 * The uncertainty of each fitted parameter in the units the user sees: the span between solutions
 * where they disagree, else one local standard error. Missing for a parameter with neither.
 */
export function uncertainties(
  fit: FitState,
  mode: FitModeDescription,
  scattering: string | null,
): Map<string, { text: string; varies: boolean }> {
  const found = new Map<string, { text: string; varies: boolean }>();
  const report = engineReport(fit);
  if (report === null || fit.status !== "done") {
    return found;
  }
  const spans = report.span_between_minima ?? {};
  const profiles = report.profiles ?? {};
  const errors = fit.result.parameter_errors;
  const grid = report.nested?.window ?? {};
  const open = report.nested?.window_open ?? {};
  for (const parameter of visibleParameters(mode, scattering)) {
    const window = grid[parameter.name]?.map((v) =>
      coreToDisplay(parameter, v),
    );
    if (window?.length === 2 && window[0] !== window[1]) {
      const [low, high] = window as [number, number];
      // A window that reaches an end of the searched grid is open there.
      const [lowOpen, highOpen] = open[parameter.name] ?? [false, false];
      found.set(parameter.name, {
        text: withUnit(
          text.gridRange(
            shown(Math.min(low, high)),
            shown(Math.max(low, high)),
            low <= high ? lowOpen : highOpen,
            low <= high ? highOpen : lowOpen,
          ),
          parameter.display_unit,
        ),
        varies: false,
      });
      continue;
    }
    const range = profileText(profiles[parameter.name], (v) =>
      coreToDisplay(parameter, v),
    );
    if (range !== null) {
      found.set(parameter.name, {
        text: withUnit(range, parameter.display_unit),
        varies: false,
      });
      continue;
    }
    const span = spans[parameter.name];
    const error = errors[parameter.name];
    const ends = span?.map((v) => coreToDisplay(parameter, v));
    if (ends?.length === 2 && ends.every(Number.isFinite)) {
      const [low, high] = ends as [number, number];
      found.set(parameter.name, {
        text: withUnit(
          text.span(shown(Math.min(low, high)), shown(Math.max(low, high))),
          parameter.display_unit,
        ),
        varies: true,
      });
    } else if (error !== undefined && error !== null) {
      found.set(parameter.name, {
        text: withUnit(
          text.plusMinus(shown(Math.abs(coreToDisplay(parameter, error)))),
          parameter.display_unit,
        ),
        varies: false,
      });
    }
  }
  return found;
}

/**
 * The range of values the data allow, from a parameter's χ² profile, in the units the user sees:
 * an end where the profile stopped before χ² rose past the threshold (at a bound, outside the
 * model's domain or out of time) is open, "≤" or "≥" it. Null without a profile.
 */
function profileText(
  profile: ProfileRange | undefined,
  toDisplay: (value: number) => number,
): string | null {
  if (profile === undefined) {
    return null;
  }
  const ends = [
    { value: toDisplay(profile.lower), open: profile.lower_limit !== "chi2" },
    { value: toDisplay(profile.upper), open: profile.upper_limit !== "chi2" },
  ];
  if (!ends.every(({ value }) => Number.isFinite(value))) {
    return null;
  }
  // A display unit can reverse the order, so the open marks follow the values.
  const [first, second] = ends as [
    (typeof ends)[number],
    (typeof ends)[number],
  ];
  const [low, high] =
    first.value <= second.value ? [first, second] : [second, first];
  return text.span(
    low.open ? text.atMost(shown(low.value)) : shown(low.value),
    high.open ? text.atLeast(shown(high.value)) : shown(high.value),
  );
}

export interface SolutionColumn {
  label: string;
  chi2: string;
  status: AlternativeStatus;
  start: string;
}

export interface SolutionRow {
  name: string;
  symbol: string;
  /** The unit of the values, as the user sees it, or empty for a plain number. */
  unit: string;
  values: string[];
  varies: boolean;
}

/** Only a converged refinement is "refined": one the budget or the solver stopped is not. */
function alternativeStatus(status: string): AlternativeStatus {
  switch (status) {
    case "converged":
      return "refined";
    case "stalled":
    case "not_refined":
    case "exact_twin":
      return status;
    default:
      return "cut_short";
  }
}

/** How far the best solution got, from the status of the whole fit. */
function bestStatus(status: string): AlternativeStatus {
  switch (status) {
    case "stalled":
      return "stalled";
    case "budget_reached":
    case "iteration_limit":
      return "cut_short";
    default:
      return "refined";
  }
}

/** A difference with its sign, so that one below the best is not shown as one above it. */
function signed(value: number): string {
  return value < 0 ? shown(value) : `+${shown(value)}`;
}

/** Where a start came from: the user's values or one of the Latin-hypercube points. */
export function startText(start: string, starts: number): string {
  if (start === "start") {
    return text.fromYourStart;
  }
  const lhs = /^lhs\[(\d+)\]$/.exec(start);
  return lhs === null
    ? start
    : text.fromLhs(Number(lhs[1]) + 1, Math.max(starts - 1, 0));
}

/**
 * The best solution and every other one within Δχ², side by side, over the fitted parameters.
 * Null when the result is not the engine's, and empty columns past the best when it found none.
 */
export function solutionTable(
  fit: FitState,
  mode: FitModeDescription,
  scattering: string | null,
): { columns: SolutionColumn[]; rows: SolutionRow[] } | null {
  const report = engineReport(fit);
  if (report === null || fit.status !== "done") {
    return null;
  }
  const best = fit.result.parameters;
  const varies = new Set(report.varies_between_minima);
  const statuses = fit.result.parameter_status;
  const fitted = visibleParameters(mode, scattering).filter(
    ({ name, role }) =>
      role === "fitted" &&
      statuses[name] !== "held" &&
      statuses[name] !== "fixed" &&
      typeof best[name] === "number",
  );
  const columns: SolutionColumn[] = [
    {
      label: text.best,
      chi2: text.chi2Of(shown(report.chi2)),
      status: bestStatus(fit.result.status),
      start: startText(report.best_start, report.starts_requested),
    },
    ...report.alternatives.map((alternative, at) => ({
      label: text.solution(at + 2),
      chi2: text.deltaChi2Of(signed(alternative.chi2 - report.chi2)),
      status: alternativeStatus(alternative.status),
      // A twin is the best relabelled, so its start says nothing of its own.
      start:
        alternative.status === "exact_twin"
          ? text.twinOfBest
          : startText(alternative.start, report.starts_requested),
    })),
  ];
  const rows = fitted.map((parameter) => ({
    name: parameter.name,
    symbol: parameterSymbol(parameter.name),
    unit:
      (STRINGS.fit.valueUnits as Record<string, string>)[
        parameter.display_unit
      ] ?? "",
    values: [best, ...report.alternatives.map((a) => a.parameters)].map(
      (values) => {
        const value = values[parameter.name];
        return value === undefined || value === null
          ? STRINGS.results.noValue
          : shown(coreToDisplay(parameter, value));
      },
    ),
    varies: varies.has(parameter.name),
  }));
  return { columns, rows };
}

/** How the search went, the errors it used and how well each quantity fits, one line each. */
export function searchFacts(
  report: EngineReport,
  symbol: (quantity: string) => string,
  interpolated = false,
): { label: string; value: string }[] {
  const quantities = Object.keys(report.errors);
  const percent = (value: number) =>
    `${formatNumber(Number((value * 100).toPrecision(3)))} %`;
  const errors =
    report.error_model === "relative"
      ? text.relativeErrors(
          quantities.map(
            (q) => `${percent(report.errors[q] ?? 0)} ${symbol(q)}`,
          ),
          report.sigma_from === "model",
        )
      : text.absoluteErrors(quantities.map(symbol));
  const adequacy = Object.entries(report.adequacy);
  const grid = report.nested;
  return [
    {
      label: text.search,
      value:
        grid !== null && grid !== undefined
          ? (grid.bands ?? 2) === 3
            ? text.searchGrids(grid.points, grid.refined, shown(grid.elapsed_s))
            : text.searchGrid(
                grid.points,
                grid.refined,
                shown(grid.elapsed_s),
                searchedBand(grid),
              )
          : text.searchText(
              report.starts_refined,
              report.starts_requested,
              shown(report.elapsed_s),
              formatNumber(report.budget_s),
              report.seed,
            ),
    },
    { label: text.errors, value: errors },
    {
      label: text.chi2PerQuantity,
      // χ² against interpolated data, a smooth curve, does not test the noise.
      value: adequacy
        .map(([q, a]) =>
          interpolated
            ? text.noRuns(symbol(q))
            : text.chi2Points(symbol(q), shown(a.chi2), a.points),
        )
        .join(" · "),
    },
    {
      label: text.runs,
      value: adequacy
        .map(([q, a]) =>
          // Interpolated points are not independent, so their runs are not tested.
          a.runs_z === null
            ? text.noRuns(symbol(q))
            : text.runsOf(symbol(q), a.runs, shown(a.expected_runs)),
        )
        .join(" · "),
    },
  ];
}

/**
 * The χ²/dof tile of a finished fit, or null when there is none to show. Interpolated data are a
 * smooth curve through the measurements, so χ² against them stays well below 1 for a correct model
 * and says nothing about the noise: such a fit shows no tile.
 */
export function fitChi2(
  fit: FitState,
  interpolated: boolean,
): { value: string; detail: string } | null {
  if (interpolated) {
    return null;
  }
  const engine = engineReport(fit);
  if (engine !== null) {
    return reducedChi2(engine);
  }
  const stated = statedErrorChi2(fit);
  return stated === null ? null : reducedChi2(stated, true);
}

/**
 * Whether `fit` was made on interpolated data: as the session's runs recorded it when the fit
 * started, as the switch can move while a fit runs; otherwise, as for a restored fit, the switch.
 */
export function fitInterpolated(
  fit: FitState,
  runs: readonly FitRun[],
  switchedOn: boolean,
): boolean {
  if (fit.status !== "done") {
    return switchedOn;
  }
  const run = runs.find(({ result }) => result === fit.result);
  return run === undefined ? switchedOn : run.interpolation.enabled;
}

// The scattering weights and crossovers a two-step fit's S step sets alike, unless held.
const WEIGHTS = new Set([
  "B",
  "G",
  "C",
  "D",
  "b2.weight",
  "b3.weight",
  "b1.crossover_ratio",
  "b2.crossover_ratio",
  "b3.crossover_ratio",
]);

/**
 * What the S step of a two-step fit fitted: S, and R_H where its report has R_H (an S + ρ + R_H
 * fit with Hall data). A nested fit's own S steps fit S alone.
 */
export function structureSource(engine: EngineReport): "S" | "S and R_H" {
  return engine.band_parameters_from === "seebeck" &&
    engine.seebeck_step?.adequacy != null &&
    "hall" in engine.seebeck_step.adequacy
    ? "S and R_H"
    : "S";
}

/**
 * What a two-step fit took from S (and R_H), named by the symbols of the result table's `rows`, or
 * null for any other fit. With more than one band it says how they were weighted in the S step:
 * alike, as started for ionized impurities, or with the weights the user held.
 */
export function twoStepNote(
  engine: EngineReport,
  rows: readonly { name: string; symbol: string }[],
  bands: number,
  scattering: string | null,
  held: readonly string[],
): string | null {
  if (
    engine.band_parameters_from !== "seebeck" &&
    engine.band_parameters_from !== "nested"
  )
    return null;
  const fromS = new Set(engine.conditional_on ?? []);
  // A nested fit chose the band offsets and the mass ratios on its grids, not from S alone.
  if (engine.band_parameters_from === "nested") {
    for (const name of [
      "band_offset_k",
      "mass_ratio",
      "b2.edge_offset_k",
      "b2.mass_ratio",
      "b3.edge_offset_k",
      "b3.mass_ratio",
    ]) {
      fromS.delete(name);
    }
  }
  const symbols = rows
    .filter((row) => fromS.has(row.name))
    .map((row) => row.symbol);
  const weights =
    scattering === "ionized"
      ? "started"
      : held.some((name) => WEIGHTS.has(name))
        ? "held"
        : "alike";
  return STRINGS.results.engineTwoStepNote(
    symbols.length === 0
      ? STRINGS.results.engineTwoStepBands
      : STRINGS.results.engineTwoStepList(symbols),
    symbols.length === 0 ? 2 : symbols.length,
    bands,
    weights,
    structureSource(engine),
  );
}
