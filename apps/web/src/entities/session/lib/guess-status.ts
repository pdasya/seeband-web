import { formatNumber, withDecimalComma } from "@shared/lib/numbers";

import { SESSION_STRINGS } from "../config/strings";
import type { FitState, GuessOutcome } from "../model/store";
import type { FitBadge } from "./fit-status";

const { fit: text } = SESSION_STRINGS;

function kelvin(value: number): string {
  return withDecimalComma(String(Math.round(value * 10) / 10));
}

export function guessBadge(
  outcome: GuessOutcome | null,
  fit: FitState,
): FitBadge | null {
  return outcome?.kind === "applied" && fit.status === "idle"
    ? {
        status: "suggested",
        detail: outcome.netRange
          ? text.guessNet(
              formatNumber(outcome.netRange.min_temperature_k),
              formatNumber(outcome.netRange.max_temperature_k),
            )
          : text.guessNumericalBadge,
      }
    : null;
}

export function guessMessages(outcome: GuessOutcome | null): string[] {
  if (outcome === null) {
    return [];
  }
  const warnings = outcome.warnings.flatMap((warning) => {
    const known: Record<string, string> = text.guessWarnings;
    const message = known[warning];

    return message === undefined ? [] : [message];
  });
  switch (outcome.kind) {
    case "unsupported":
      return [text.guessUnsupported[outcome.reason], ...warnings];
    case "unchanged":
      return warnings;
    case "applied":
      return warnings;
    case "no_net":
      return [
        text.guessNoNet(
          kelvin(outcome.firstK),
          kelvin(outcome.lastK),
          outcome.available
            .map(
              ({ min_temperature_k: low, max_temperature_k: high }) =>
                `${formatNumber(low)}–${formatNumber(high)} K`,
            )
            .join(", "),
        ),
        ...warnings,
      ];
    case "not_finite":
      return [text.guessNotFinite, ...warnings];
    case "needs_mass":
      return [text.guessNeedsMass, ...warnings];
    case "failed":
      return [
        outcome.code === "rate_limited" ? text.guessLimited : text.guessFailed,
      ];
    default:
      return [];
  }
}
