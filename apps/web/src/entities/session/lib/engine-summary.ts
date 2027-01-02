import type { components } from "@seeband/api-client";

import {
  coreToDisplay,
  parameterSymbol,
  searchedBand,
  visibleParameters,
} from "@entities/fit-model/@x/session";
import { QUANTITIES, type Quantity, type Schema } from "@shared/api";
import { formatNumber } from "@shared/lib/numbers";

import { SESSION_STRINGS } from "../config/strings";
import type { FitRun, FitState } from "../model/store";
import type { Uncertainty } from "./uncertainty-text";

export type EngineReport = components["schemas"]["EngineReport"];
export type StatedErrorChi2 = components["schemas"]["StatedErrorChi2"];
type ProfileRange = components["schemas"]["ProfileRange"];
type AlternativeStatus =
  "refined" | "stalled" | "cut_short" | "not_refined" | "exact_twin";

// χ²/dof this far from 1 reads as smaller or larger than the stated errors. A reading, not a test:
// the errors are stated, not this sample's noise.
const CHI2_LOW = 0.5;
const CHI2_HIGH = 2;

const text = SESSION_STRINGS.results.engine;

export const engineReport = (fit: FitState): EngineReport | null => {
  if (fit.status !== "done" || fit.result.status === "failed") {
    return null;
  }

  return fit.result.diagnostics?.engine ?? null;
};

const shown = (value: number): string =>
  formatNumber(Number(value.toPrecision(4)));

export const withUnit = (value: string, unit: string): string => {
  const units: Record<string, string> = SESSION_STRINGS.fit.valueUnits;
  const shownUnit = units[unit];

  return shownUnit === undefined ? value : `${value} ${shownUnit}`;
};

/**
 * χ² under the documented errors of a verified fit, which minimised its stage objectives instead.
 */
export const statedErrorChi2 = (fit: FitState): StatedErrorChi2 | null => {
  if (fit.status !== "done" || fit.result.status === "failed") {
    return null;
  }
  const diagnostics = fit.result.diagnostics;

  if (!diagnostics || diagnostics.engine) {
    return null;
  }

  return diagnostics.stated_errors ?? null;
};

const errorsText = (report: StatedErrorChi2): string => {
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
};

/**
 * A verified fit did not minimise `stated` χ², so a large value may also mean it is off its
 * minimum.
 */
export const reducedChi2 = (
  report: Pick<EngineReport, "chi2" | "dof" | "reduced_chi2"> | StatedErrorChi2,
  stated = false,
): {
  value: string;
  detail: string;
} => {
  const chi2 = shown(report.chi2);
  const errors = stated ? errorsText(report as StatedErrorChi2) : "";

  if (report.reduced_chi2 === null || report.reduced_chi2 === undefined) {
    return {
      value: SESSION_STRINGS.results.noValue,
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
};

/** χ² of the curves shown; sessions saved before `curve_chi2` have only the one minimised. */
const engineChi2 = (engine: EngineReport): ReturnType<typeof reducedChi2> => {
  if (engine.curve_chi2) {
    return reducedChi2({ ...engine.curve_chi2, dof: engine.dof });
  }
  const { value, detail } = reducedChi2(engine);

  return {
    value,
    detail:
      engine.error_model === "relative"
        ? `${detail} ${text.chi2BeforeLast}`
        : detail,
  };
};

const chi2PerPoint = (fit: FitState, quantity: Quantity): number | null => {
  const engine = engineReport(fit);

  if (engine !== null) {
    const found = engine.adequacy[quantity];

    return found === undefined || found.points === 0
      ? null
      : (engine.curve_chi2?.by_quantity[quantity] ?? found.chi2) / found.points;
  }
  const report = statedErrorChi2(fit);
  const chi2 = report?.chi2_by_quantity[quantity];
  const points = report?.points_counted?.[quantity];

  return chi2 === undefined || points === undefined || points === 0
    ? null
    : chi2 / points;
};

/**
 * Names the curves that miss their data by more than the errors allow, which a settled fit can do
 * as well. Null where there is none or the result does not say: no claim that the model is right.
 */
export const notDescribedText = (fit: FitState): string | null => {
  const missed = QUANTITIES.filter(
    (quantity) => (chi2PerPoint(fit, quantity) ?? 0) > CHI2_HIGH,
  ).map((quantity) => text.quantitySymbols[quantity] ?? quantity);

  return missed.length === 0 ? null : text.notDescribed(missed.join(", "));
};

const LEVEL_AT_0_K = "derived_mu_0_k";

type Parameter = Schema<"FitModeResponse">["parameters"][number];

interface UncertaintySources {
  /** The profiles are those of a step that fitted S alone. */
  twoStep: boolean;
  grid: Record<string, number[] | undefined>;
  // The neural net's search: its χ² window, and no narrower local error in its place.
  net: readonly string[] | null;
  open: Record<string, [boolean, boolean] | undefined>;
  profiles: NonNullable<EngineReport["profiles"]>;
  spans: Record<string, number[] | undefined>;
  errors: Record<string, number | null | undefined>;
}

type Ends = readonly [
  { value: number; open: boolean },
  { value: number; open: boolean },
];

/** In display units, which can reverse the order, so the open marks follow the values. */
const rangeOf = (
  parameter: Parameter,
  ends: Ends,
  source: Extract<Uncertainty, { kind: "range" }>["source"],
): Uncertainty | null => {
  const [first, second] = ends.map(({ value, open }) => ({
    value: coreToDisplay(parameter, value),
    open,
  })) as [Ends[0], Ends[1]];

  if (![first, second].every(({ value }) => Number.isFinite(value))) {
    return null;
  }
  const [low, high] =
    first.value <= second.value ? [first, second] : [second, first];

  return {
    kind: "range",
    low: low.value,
    high: high.value,
    lowOpen: low.open,
    highOpen: high.open,
    source,
  };
};

// A window that reaches an end of the searched grid is open there.
const gridUncertainty = (
  parameter: Parameter,
  { grid, open }: UncertaintySources,
): Uncertainty | null => {
  const window = grid[parameter.name];

  if (window?.length !== 2 || window[0] === window[1]) {
    return null;
  }
  const [low, high] = window as [number, number];
  const [lowOpen, highOpen] = open[parameter.name] ?? [false, false];

  return rangeOf(
    parameter,
    [
      { value: low, open: lowOpen },
      { value: high, open: highOpen },
    ],
    // The net and the grid both score a layout by S (and R_H), never by ρ.
    "seebeck",
  );
};

// An end where the χ² profile stopped short of the threshold (at a bound, outside the domain or
// out of time) is open.
const profileUncertainty = (
  parameter: Parameter,
  profile: ProfileRange | undefined,
  source: "fit" | "seebeckAlone",
): Uncertainty | null =>
  profile === undefined
    ? null
    : rangeOf(
        parameter,
        [
          { value: profile.lower, open: profile.lower_limit !== "chi2" },
          { value: profile.upper, open: profile.upper_limit !== "chi2" },
        ],
        source,
      );

const spanOrErrorUncertainty = (
  parameter: Parameter,
  { spans, errors }: UncertaintySources,
): Uncertainty | null => {
  const error = errors[parameter.name];
  const ends = spans[parameter.name];
  const span =
    ends?.length === 2
      ? rangeOf(
          parameter,
          ends.map((value) => ({ value, open: false })) as unknown as Ends,
          "solutions",
        )
      : null;

  if (span !== null) {
    return span;
  }

  return error !== undefined && error !== null && Number.isFinite(error)
    ? { kind: "error", error: Math.abs(coreToDisplay(parameter, error)) }
    : null;
};

const uncertaintyOf = (
  parameter: Parameter,
  sources: UncertaintySources,
): Uncertainty | null => {
  const fromGrid = gridUncertainty(parameter, sources);

  if (fromGrid !== null) {
    return fromGrid;
  }

  if (sources.net?.includes(parameter.name) === true) {
    return null;
  }

  return (
    profileUncertainty(
      parameter,
      sources.profiles[parameter.name],
      sources.twoStep ? "seebeckAlone" : "fit",
    ) ?? spanOrErrorUncertainty(parameter, sources)
  );
};

const uncertaintySources = (
  report: EngineReport,
  errors: UncertaintySources["errors"],
): UncertaintySources => ({
  spans: report.span_between_minima ?? {},
  profiles: report.profiles ?? {},
  errors,
  grid: report.nested?.window ?? {},
  net:
    report.nested?.search === "net"
      ? Object.keys(report.nested.searched)
      : null,
  open: report.nested?.window_open ?? {},
  twoStep: report.band_parameters_from === "seebeck",
});

/** The range a value may move in, where the fit looked for one, else one local standard error. */
export const uncertainties = (
  fit: FitState,
  mode: Schema<"FitModeResponse">,
  scattering: string | null,
): Map<string, Uncertainty> => {
  const found = new Map<string, Uncertainty>();
  const report = engineReport(fit);

  if (report === null || fit.status !== "done") {
    return found;
  }
  const sources = uncertaintySources(report, fit.result.parameter_errors);
  for (const parameter of visibleParameters(mode, scattering)) {
    const entry = uncertaintyOf(parameter, sources);

    if (entry !== null) {
      found.set(parameter.name, entry);
    }
  }
  const level = mode.parameters.find(({ name }) => name === "mu_300_k");
  // Only a fit of a file saved with E_F, which was the level at 0 K, gives its error.
  const entry =
    level && spanOrErrorUncertainty({ ...level, name: LEVEL_AT_0_K }, sources);

  if (entry != null) {
    found.set(LEVEL_AT_0_K, entry);
  }

  return found;
};

export interface SolutionColumn {
  label: string;
  chi2: string;
  status: AlternativeStatus;
  start: string;
}

export interface SolutionRow {
  name: string;
  symbol: string;
  unit: string;
  values: string[];
  varies: boolean;
}

/** Only a converged refinement is "refined": one the budget or the solver stopped is not. */
const alternativeStatus = (status: string): AlternativeStatus => {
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
};

const bestStatus = (status: string): AlternativeStatus => {
  switch (status) {
    case "stalled":
      return "stalled";
    case "budget_reached":
    case "iteration_limit":
      return "cut_short";
    default:
      return "refined";
  }
};

const signed = (value: number): string =>
  value < 0 ? shown(value) : `+${shown(value)}`;

/** The start of an alternative that is the fit for the other carrier type. */
const CARRIER_TYPE_START = /^type ([np])$/;

/** The core fitted both carrier types, and the data do not tell them apart. */
export const carrierTypesTie = (result: Schema<"FitResponse">): boolean =>
  result.status === "not_determined" &&
  (result.diagnostics?.engine?.alternatives ?? []).some(({ start }) =>
    CARRIER_TYPE_START.test(start),
  );

export const startText = (start: string, starts: number): string => {
  if (start === "start") {
    return text.fromYourStart;
  }
  const type = CARRIER_TYPE_START.exec(start)?.[1];

  if (type !== undefined) {
    return text.fromType(type);
  }
  const lhs = /^lhs\[(\d+)\]$/.exec(start);

  return lhs === null
    ? start
    : text.fromLhs(Number(lhs[1]) + 1, Math.max(starts - 1, 0));
};

export const solutionTable = (
  fit: FitState,
  mode: Schema<"FitModeResponse">,
  scattering: string | null,
): { columns: SolutionColumn[]; rows: SolutionRow[] } | null => {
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
      // Only differences here: they are of the χ² the fit minimised, not of the one shown above.
      chi2: text.deltaChi2Of(shown(0)),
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
      (SESSION_STRINGS.fit.valueUnits as Record<string, string>)[
        parameter.display_unit
      ] ?? "",
    values: [best, ...report.alternatives.map((a) => a.parameters)].map(
      (values) => {
        const value = values[parameter.name];

        return value === undefined || value === null
          ? SESSION_STRINGS.results.noValue
          : shown(coreToDisplay(parameter, value));
      },
    ),
    varies: varies.has(parameter.name),
  }));

  return { columns, rows };
};

export const searchFacts = (
  report: EngineReport,
  symbol: (quantity: string) => string,
  interpolated = false,
): { label: string; value: string }[] => {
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
            : (grid.search === "net" ? text.searchNet : text.searchGrid)(
                grid.search === "net" ? (grid.proposals ?? 0) : grid.points,
                grid.refined,
                shown(grid.elapsed_s),
                searchedBand(grid),
              )
          : text.searchText({
              refined: report.starts_refined,
              requested: report.starts_requested,
              elapsed: shown(report.elapsed_s),
              budget: formatNumber(report.budget_s),
              seed: report.seed,
            }),
    },
    { label: text.errors, value: errors },
    {
      label: text.chi2PerQuantity,
      // χ² against interpolated data, a smooth curve, does not test the noise.
      value: adequacy
        .map(([q, a]) =>
          interpolated
            ? text.noRuns(symbol(q))
            : text.chi2Points(
                symbol(q),
                shown(report.curve_chi2?.by_quantity[q] ?? a.chi2),
                a.points,
              ),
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
};

/**
 * Interpolated data are a smooth curve, so χ² against them says nothing about the noise: no tile.
 */
export const fitChi2 = (
  fit: FitState,
  interpolated: boolean,
): { value: string; detail: string } | null => {
  if (interpolated) {
    return null;
  }
  const engine = engineReport(fit);

  if (engine !== null) {
    return engineChi2(engine);
  }
  const stated = statedErrorChi2(fit);

  return stated === null ? null : reducedChi2(stated, true);
};

/** As the run recorded it at the start, since the switch can move during a fit; else the switch. */
export const fitInterpolated = (
  fit: FitState,
  runs: readonly FitRun[],
  switchedOn: boolean,
): boolean => {
  if (fit.status !== "done") {
    return switchedOn;
  }
  const run = runs.find(({ result }) => result === fit.result);

  return run === undefined ? switchedOn : run.interpolation.enabled;
};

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
 * With several bands, says how the S step weighted them: alike, as started for ionized impurities,
 * or as the user held them.
 */
export const twoStepNote = ({
  engine,
  rows,
  bands,
  scattering,
  held,
}: {
  engine: EngineReport;
  rows: readonly { name: string; symbol: string }[];
  bands: number;
  scattering: string | null;
  held: readonly string[];
}): string | null => {
  if (
    engine.band_parameters_from !== "seebeck" &&
    engine.band_parameters_from !== "nested"
  ) {
    return null;
  }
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

  return SESSION_STRINGS.results.engineTwoStepNote(
    symbols.length === 0
      ? SESSION_STRINGS.results.engineTwoStepBands
      : SESSION_STRINGS.results.engineTwoStepList(symbols),
    symbols.length === 0 ? 2 : symbols.length,
    bands,
    weights,
  );
};
