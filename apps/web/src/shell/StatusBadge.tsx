import { Badge } from "@/components/ui/badge";
import { STRINGS } from "@/strings";

export type FitStatus = keyof typeof STRINGS.status;

const VARIANTS = {
  running: "info",
  converged: "neutral",
  finished: "neutral",
  settled: "neutral",
  settledAtBound: "warning",
  stalled: "warning",
  notDetermined: "warning",
  iterationLimit: "warning",
  stopped: "neutral",
  failed: "destructive",
  suggested: "suggestion",
} as const satisfies Record<FitStatus, string>;

/**
 * `converged` means that a fit stopped by its rule, not that its result is sound, so it is not
 * green.
 *
 * It is not a live region: with an iteration in `detail`, a screen reader would read out each one.
 * FS8 decides what to announce.
 */
export function StatusBadge({
  status,
  detail,
}: {
  status: FitStatus;
  detail?: string;
}) {
  const text = STRINGS.status[status];
  return (
    <Badge variant={VARIANTS[status]}>
      {detail === undefined ? text : `${text} ${detail}`}
    </Badge>
  );
}
