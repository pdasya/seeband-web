import { AlertCircleIcon } from "lucide-react";

import { MEASUREMENT_STRINGS } from "@entities/measurement";
import { type SessionState } from "@entities/session";
import { formatNumber } from "@shared/lib/numbers";
import { Subscripted } from "@shared/lib/subscripts";
import { Alert, AlertDescription } from "@shared/ui/alert";

import { type FitRange } from "../model/use-interpolation";

const { data: text } = MEASUREMENT_STRINGS;

type Interpolation = SessionState["interpolation"];

const workingText = (interpolation: Interpolation): string =>
  interpolation.enabled && interpolation.loading
    ? text.interpolation.working
    : "";

const rangeText = (
  interpolation: Interpolation,
  range: FitRange | null,
): string =>
  interpolation.enabled && !interpolation.loading && range !== null
    ? `${text.interpolation.range} ${formatNumber(range.minK)}–${formatNumber(range.maxK)} K`
    : "";

const noRangeText = (
  interpolation: Interpolation,
  range: FitRange | null,
): string =>
  interpolation.enabled && range === null ? text.interpolation.noRange : "";

export const InterpolationStatus = ({
  interpolation,
  range,
}: {
  interpolation: Interpolation;
  range: FitRange | null;
}) => (
  <div role="status" className="text-xs text-muted-foreground">
    {workingText(interpolation)}
    {rangeText(interpolation, range)}
    {noRangeText(interpolation, range)}
  </div>
);

export const InterpolationAlerts = ({
  interpolation,
  flags,
}: {
  interpolation: Interpolation;
  flags: readonly string[];
}) => (
  <>
    {interpolation.failure !== null && interpolation.enabled && (
      <Alert variant="destructive">
        <AlertCircleIcon aria-hidden="true" />
        <AlertDescription>
          <Subscripted text={interpolation.failure} />
        </AlertDescription>
      </Alert>
    )}
    {flags.length > 0 && !interpolation.loading && (
      <Alert variant="warning">
        <AlertCircleIcon aria-hidden="true" />
        <AlertDescription>
          <ul className="m-0 list-none p-0">
            {flags.map((flag, index) => (
              <li key={index}>
                <Subscripted text={flag} />
              </li>
            ))}
          </ul>
        </AlertDescription>
      </Alert>
    )}
  </>
);
