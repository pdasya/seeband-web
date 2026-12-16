import { formatNumber } from "@/lib/numbers";
import { BOLTZMANN_EV_PER_K } from "@/model/chartTabs";
import { carrierValidationMessage } from "@/model/explicitDpb";
import type { FitBlocker } from "@/model/fitRequest";
import { parameterSymbol } from "@/model/parameters";
import type { FitState, Quantity } from "@/session/store";
import type { FitStatus } from "@/shell/StatusBadge";
import { STRINGS } from "@/strings";

const { fit: text, data: dataText } = STRINGS;

export interface FitBadge {
  status: FitStatus;
  detail?: string;
}

/** A nested DPB fit's grid point, from its last iteration: its number, Δ in eV and m₂/m₁. */
function gridPoint(
  fit: Extract<FitState, { status: "running" }>,
): string | null {
  const offset = fit.lastParameters?.band_offset_k;
  const ratio = fit.lastParameters?.mass_ratio;
  // The core names each grid point "grid <n> <Δ> eV x <m₂/m₁>", numbered from 1.
  const point = /^grid (\d+) /.exec(fit.lastStart ?? "")?.[1];
  if (
    point === undefined ||
    typeof offset !== "number" ||
    typeof ratio !== "number"
  ) {
    return null;
  }
  return text.gridPoint(
    Number(point),
    formatNumber(Number((offset * BOLTZMANN_EV_PER_K).toPrecision(2))),
    formatNumber(Number(ratio.toPrecision(2))),
  );
}

function atIteration(iterative: boolean, iteration: number | null) {
  return iterative && iteration !== null ? iteration : null;
}

/**
 * A single-pass mode has no iterations, so it never shows a counter. Before a fit there is no status.
 */
export function fitBadge(fit: FitState, iterative: boolean): FitBadge | null {
  switch (fit.status) {
    case "idle":
      return null;
    case "waiting":
      return { status: "running", detail: text.queued };
    case "running": {
      const iteration = atIteration(iterative, fit.iteration);
      const grid = gridPoint(fit);
      if (grid !== null) {
        return { status: "running", detail: grid };
      }
      // A nested fit's far fit and refinements are not grid points: no counter of events.
      if (/^(far|refined) /.test(fit.lastStart ?? "")) {
        return { status: "running" };
      }
      return iteration === null
        ? { status: "running" }
        : { status: "running", detail: text.atIteration(iteration) };
    }
    case "stopped": {
      const iteration = atIteration(iterative, fit.iteration);
      return iteration === null
        ? { status: "stopped" }
        : { status: "stopped", detail: text.stoppedAt(iteration) };
    }
    case "failed":
      return { status: "failed" };
    case "done": {
      const { status } = fit.result;
      if (status === "stalled") {
        return { status: "stalled" };
      }
      if (status === "iteration_limit") {
        return { status: "iterationLimit" };
      }
      if (status === "not_determined") {
        return { status: "notDetermined" };
      }
      if (status === "budget_reached") {
        return { status: "budgetReached" };
      }
      if (status === "failed") {
        return { status: "failed" };
      }
      if (status === "stopped") {
        return { status: "stopped" };
      }
      return boundLimited(fit) === null
        ? { status: "settled" }
        : { status: "settledAtBound" };
    }
    default:
      return null;
  }
}

/**
 * The symbols of the parameters whose bound holds a converged verified fit (#325): the stage that
 * fits each would still improve past it. Null when there are none.
 */
export function boundLimited(fit: FitState): string | null {
  if (fit.status !== "done" || fit.result.status !== "converged") {
    return null;
  }
  const names = fit.result.diagnostics?.bound_limited ?? [];
  return names.length === 0 ? null : names.map(parameterSymbol).join(", ");
}

/** The warning for a fit that its bounds limit, see `boundLimited`. */
export function boundLimitedText(fit: FitState): string | null {
  const names = boundLimited(fit);
  if (names === null) return null;
  // The engine tests a bound on the joint χ², the verified method on one stage.
  return fit.status === "done" && fit.result.algorithm === "fit-engine-v1"
    ? text.diagnostics.engineBoundLimited(names)
    : text.diagnostics.boundLimited(names);
}

/** What went wrong, in our own words, as the server's text is for developers. */
export function fitFailureText(fit: FitState): string | null {
  if (fit.status === "done") {
    if (fit.result.status !== "failed") {
      return null;
    }
    const fixed: Record<string, string> = text.resultFailures;
    return fixed[fit.result.message ?? ""] ?? text.resultFailed;
  }
  if (fit.status !== "failed") {
    return null;
  }
  if (fit.failure.code === "validation_error")
    return carrierValidationMessage(fit.failure.details) ?? text.failureOther;
  const known: Record<string, string> = text.failures;
  return known[fit.failure.code] ?? text.failureOther;
}

function symbols(quantities: readonly Quantity[]): string {
  return quantities
    .map((quantity) => dataText.quantities[quantity].symbol)
    .join(", ");
}

/** The data that a fit mode still lacks, in place of a status while nothing has been fitted. */
export function missingDataText(blocker: FitBlocker | null): string | null {
  return blocker?.reason === "missing_data"
    ? text.missingData(symbols(blocker.quantities))
    : null;
}

/** Why Run fit cannot be pressed. The panel shows missing data as a badge instead. */
export function fitBlockerText(blocker: FitBlocker): string {
  switch (blocker.reason) {
    case "no_mode":
      return text.blockers.noMode;
    case "invalid_density":
      return STRINGS.explicitDpb.densityRequired;
    case "invalid_valleys":
      return STRINGS.composition.valleysRequired;
    case "interpolating":
      return text.blockers.interpolating;
    case "missing_data":
      return text.missingData(symbols(blocker.quantities));
    case "unit_in_doubt":
      return text.blockers.unitInDoubt(symbols(blocker.quantities));
    case "not_interpolated":
      return `${text.blockers.notInterpolated} ${symbols(blocker.quantities)}.`;
    case "no_points_in_range":
      return `${text.blockers.noPointsInRange} ${symbols(blocker.quantities)}.`;
    case "all_held":
      return text.blockers.allHeld;
    case "start_outside_bounds":
      return `${text.blockers.startOutsideBounds} ${blocker.parameters.map(parameterSymbol).join(", ")}.`;
    default:
      return text.blockers.noMode;
  }
}
