import { SHARED_STRINGS } from "../config/strings";
import { Badge } from "./badge";

export type FitStatus = keyof typeof SHARED_STRINGS.status;

const VARIANTS = {
  running: "info",
  settled: "neutral",
  settledAtBound: "warning",
  stalled: "warning",
  notDetermined: "warning",
  iterationLimit: "warning",
  budgetReached: "warning",
  stopped: "neutral",
  failed: "destructive",
  suggested: "suggestion",
} as const satisfies Record<FitStatus, string>;

/** Not a live region: with an iteration in `detail`, a screen reader would read out each one. */
export const StatusBadge = ({
  status,
  detail,
  className,
}: {
  status: FitStatus;
  detail?: string;
  className?: string;
}) => {
  const text = SHARED_STRINGS.status[status];

  return (
    <Badge variant={VARIANTS[status]} className={className}>
      {detail === undefined ? text : `${text} ${detail}`}
    </Badge>
  );
};
