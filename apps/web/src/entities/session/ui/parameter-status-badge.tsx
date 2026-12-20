import { SHARED_STRINGS } from "@shared/config";
import { Subscripted } from "@shared/lib/subscripts";
import { Badge } from "@shared/ui/badge";

import { SESSION_STRINGS } from "../config/strings";
import type { FoundStatus, ParameterStatus } from "../lib/result-summary";

const text = SESSION_STRINGS.results.status;

/** No status is green: none of them says that a value is right. */
const FOUND_VARIANTS = {
  estimated: "neutral",
  at_bound: "warning",
  not_determined: "warning",
  weakly_identified: "warning",
  did_not_move: "warning",
  not_assessed: "neutral",
  fixed: "neutral",
  held: "neutral",
} as const satisfies Record<FoundStatus, string>;

export function foundText(status: FoundStatus): string {
  return status === "fixed" || status === "held"
    ? text[status]
    : text.found[status];
}

/** Not assessed is left to Results: after a stop it would stand beside every value. */
export function isWarning(status: ParameterStatus): boolean {
  return status.kind === "found" && FOUND_VARIANTS[status.status] === "warning";
}

/** So that a status never rests on colour. */
export function ParameterStatusBadge({ status }: { status: ParameterStatus }) {
  switch (status.kind) {
    case "found":
      return (
        <Badge variant={FOUND_VARIANTS[status.status]}>
          {foundText(status.status)}
        </Badge>
      );
    case "free":
      return (
        <Badge variant="neutral">
          {status.afterFailure ? text.freeAfterFailure : text.free}
        </Badge>
      );
    case "fixed":
      return <Badge variant="neutral">{text.fixed}</Badge>;
    case "held":
      return <Badge variant="neutral">{text.held}</Badge>;
    case "derived":
      return <Badge variant="neutral">{text.derived}</Badge>;
    default:
      return (
        <Badge variant="warning">
          <Subscripted
            text={text.needs(
              status.quantities
                .map(
                  (quantity) => SHARED_STRINGS.data.quantities[quantity].symbol,
                )
                .join(", "),
            )}
          />
        </Badge>
      );
  }
}
