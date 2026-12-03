import type { components } from "@seeband/api-client";

import { formatNumber } from "@/lib/numbers";
import {
  coreToDisplay,
  parameterSymbol,
  visibleParameters,
} from "@/model/parameters";
import type { FitModeDescription } from "@/model/selection";
import type { FitState, Quantity } from "@/session/store";
import { STRINGS } from "@/strings";

export type EngineReport = components["schemas"]["EngineReport"];
type AlternativeStatus = "refined" | "not_refined" | "exact_twin";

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

/** χ²/dof as the tile shows it, with what it says about the stated errors. */
export function reducedChi2(report: EngineReport): {
  value: string;
  detail: string;
} {
  const chi2 = shown(report.chi2);
  if (report.reduced_chi2 === null) {
    return { value: STRINGS.results.noValue, detail: text.noDof(chi2) };
  }
  const reduced = report.reduced_chi2;
  const reading =
    reduced < 0.5
      ? text.chi2Below
      : reduced > 2
        ? text.chi2Above
        : text.chi2Near;
  return {
    value: formatNumber(Number(reduced.toPrecision(2))),
    detail: text.chi2Detail(chi2, report.dof, reading),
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
  const errors = fit.result.parameter_errors;
  for (const parameter of visibleParameters(mode, scattering)) {
    const span = spans[parameter.name];
    const error = errors[parameter.name];
    if (span !== undefined) {
      const [low, high] = span.map((v) => coreToDisplay(parameter, v));
      found.set(parameter.name, {
        text: withUnit(
          text.span(
            shown(Math.min(low ?? 0, high ?? 0)),
            shown(Math.max(low ?? 0, high ?? 0)),
          ),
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

function alternativeStatus(status: string): AlternativeStatus {
  return status === "not_refined" || status === "exact_twin"
    ? status
    : "refined";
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
      status: "refined",
      start: startText(report.best_start, report.starts_requested),
    },
    ...report.alternatives.map((alternative, at) => ({
      label: text.solution(at + 2),
      chi2: text.deltaChi2Of(
        shown(Math.max(alternative.chi2 - report.chi2, 0)),
      ),
      status: alternativeStatus(alternative.status),
      start: startText(alternative.start, report.starts_requested),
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
  symbol: (quantity: Quantity) => string,
): { label: string; value: string }[] {
  const quantities = Object.keys(report.errors) as Quantity[];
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
  const adequacy = Object.entries(report.adequacy) as [
    Quantity,
    EngineReport["adequacy"][string],
  ][];
  return [
    {
      label: text.search,
      value: text.searchText(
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
      value: adequacy
        .map(([q, a]) => text.chi2Points(symbol(q), shown(a.chi2), a.points))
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
