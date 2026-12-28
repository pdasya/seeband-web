import {
  carrierValidationMessage,
  FIT_MODEL_STRINGS,
  parameterSymbol,
} from "@entities/fit-model/@x/session";
import type { Quantity } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import type { FitStatus } from "@shared/ui/status-badge";

import { SESSION_STRINGS } from "../config/strings";
import type { FitState } from "../model/store";
import type { FitBlocker } from "./fit-request";

const { fit: text } = SESSION_STRINGS;
const { data: dataText } = SHARED_STRINGS;

export interface FitBadge {
  status: FitStatus;
  detail?: string;
}

/** A nested fit's events are not iterations, so the badge names the event instead of a counter. */
const nestedDetail = (
  fit: Extract<FitState, { status: "running" }>,
): string | null => {
  const start = fit.lastStart ?? "";
  const point = /^grid (\d+) /.exec(start);

  if (point !== null) {
    return text.gridPoint(point[1] ?? "");
  }
  const proposal = /^candidate (\d+) /.exec(start);

  if (proposal !== null) {
    return text.netPoint(proposal[1] ?? "");
  }

  if (/^refin(ed|ing) /.test(start)) {
    return text.gridRefining;
  }
  const range = /^range (\d+) /.exec(start);

  if (range !== null) {
    return text.netRange(range[1] ?? "");
  }

  if (start.startsWith("far ")) {
    return text.gridOneBand;
  }

  return null;
};

const atIteration = (iterative: boolean, iteration: number | null) =>
  iterative && iteration !== null ? iteration : null;

type DoneFit = Extract<FitState, { status: "done" }>;

const DONE_BADGES: Partial<
  Record<DoneFit["result"]["status"], FitBadge["status"]>
> = {
  stalled: "stalled",
  iteration_limit: "iterationLimit",
  not_determined: "notDetermined",
  budget_reached: "budgetReached",
  failed: "failed",
  stopped: "stopped",
};

const doneBadge = (fit: DoneFit): FitBadge => {
  const status = DONE_BADGES[fit.result.status];

  if (status !== undefined) {
    return { status };
  }

  return boundLimited(fit) === null
    ? { status: "settled" }
    : { status: "settledAtBound" };
};

const runningBadge = (
  iteration: number | null,
  nested: string | null,
): FitBadge => {
  if (nested !== null) {
    return { status: "running", detail: nested };
  }

  return iteration === null
    ? { status: "running" }
    : { status: "running", detail: text.atIteration(iteration) };
};

export const fitBadge = (
  fit: FitState,
  iterative: boolean,
): FitBadge | null => {
  switch (fit.status) {
    case "idle":
      return null;
    case "waiting":
      return { status: "running", detail: text.queued };
    case "running":
      return runningBadge(
        atIteration(iterative, fit.iteration),
        nestedDetail(fit),
      );
    case "stopped": {
      const iteration = atIteration(iterative, fit.iteration);

      return iteration === null
        ? { status: "stopped" }
        : { status: "stopped", detail: text.stoppedAt(iteration) };
    }
    case "failed":
      return { status: "failed" };
    case "done":
      return doneBadge(fit);
    default:
      return null;
  }
};

/** Parameters whose bound holds a converged verified fit that would improve past it. */
const boundLimited = (fit: FitState): string | null => {
  if (fit.status !== "done" || fit.result.status !== "converged") {
    return null;
  }
  const names = fit.result.diagnostics?.bound_limited ?? [];

  return names.length === 0 ? null : names.map(parameterSymbol).join(", ");
};

export const boundLimitedText = (fit: FitState): string | null => {
  const names = boundLimited(fit);

  if (names === null) {
    return null;
  }

  // The engine tests a bound on the joint χ², the verified method on one stage.
  return fit.status === "done" && fit.result.algorithm === "fit-engine-v1"
    ? text.diagnostics.engineBoundLimited(names)
    : text.diagnostics.boundLimited(names);
};

/** In our own words, as the server's text is for developers. */
export const fitFailureText = (fit: FitState): string | null => {
  if (fit.status === "done") {
    if (fit.result.status !== "failed") {
      return null;
    }
    const fixed: Record<string, string> = text.resultFailures;

    const message = fit.result.message ?? "";
    // A note can come before the failure, as when the neural net gave no layouts.
    const key = Object.keys(fixed).find(
      (k) => message === k || message.endsWith(`. ${k}`),
    );

    return key === undefined
      ? text.resultFailed
      : (fixed[key] ?? text.resultFailed);
  }

  if (fit.status !== "failed") {
    return null;
  }

  if (fit.failure.code === "validation_error") {
    return carrierValidationMessage(fit.failure.details) ?? text.failureOther;
  }
  const known: Record<string, string> = text.failures;

  return known[fit.failure.code] ?? text.failureOther;
};

const symbols = (quantities: readonly Quantity[]): string =>
  quantities.map((quantity) => dataText.quantities[quantity].symbol).join(", ");

export const missingDataText = (blocker: FitBlocker | null): string | null =>
  blocker?.reason === "missing_data"
    ? text.missingData(symbols(blocker.quantities))
    : null;

/* eslint-disable complexity -- one case per blocker reason */
export const fitBlockerText = (blocker: FitBlocker): string => {
  switch (blocker.reason) {
    case "no_mode":
      return text.blockers.noMode;
    case "invalid_density":
      return FIT_MODEL_STRINGS.explicitDpb.densityRequired;
    case "invalid_valleys":
      return FIT_MODEL_STRINGS.composition.valleysRequired;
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
};
/* eslint-enable complexity */
