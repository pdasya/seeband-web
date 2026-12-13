import { Badge } from "@/components/ui/badge";
import { STRINGS } from "@/strings";

export type FitStatus = keyof typeof STRINGS.status;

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

/**
 * It is not a live region: with an iteration in `detail`, a screen reader would read out each one.
 * FS8 decides what to announce.
 */
export function StatusBadge({
  status,
  detail,
  className,
}: {
  status: FitStatus;
  detail?: string;
  className?: string;
}) {
  const text = STRINGS.status[status];
  return (
    <Badge variant={VARIANTS[status]} className={className}>
      {detail === undefined ? text : `${text} ${detail}`}
    </Badge>
  );
}
