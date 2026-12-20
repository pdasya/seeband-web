import { AlertCircleIcon } from "lucide-react";
import { type ReactNode, useId } from "react";

import { flagsOf, MEASUREMENT_STRINGS } from "@entities/measurement";
import { useSessionStore } from "@entities/session";
import { QUANTITIES } from "@shared/api";
import { formatNumber } from "@shared/lib/numbers";
import { Subscripted } from "@shared/lib/subscripts";
import { Alert, AlertDescription } from "@shared/ui/alert";
import { Switch } from "@shared/ui/switch";

import { useFitRange } from "../model/use-interpolation";

const { data: text } = MEASUREMENT_STRINGS;

export const InterpolationSwitch = ({ trail }: { trail?: ReactNode } = {}) => {
  const id = useId();
  const interpolation = useSessionStore((state) => state.interpolation);
  const setEnabled = useSessionStore((state) => state.setInterpolationEnabled);
  const range = useFitRange();

  const flags = interpolation.enabled
    ? QUANTITIES.flatMap((quantity) => flagsOf(quantity, interpolation))
    : [];

  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5">
        <div className="flex items-center gap-2">
          <Switch
            id={id}
            aria-label={text.interpolation.toggleName}
            checked={interpolation.enabled}
            onCheckedChange={setEnabled}
          />
          <label htmlFor={id} className="text-xs whitespace-nowrap">
            {text.interpolation.toggle}
          </label>
        </div>
        {trail}
      </div>
      <div role="status" className="text-xs text-muted-foreground">
        {interpolation.enabled && interpolation.loading
          ? text.interpolation.working
          : ""}
        {interpolation.enabled && !interpolation.loading && range !== null
          ? `${text.interpolation.range} ${formatNumber(range.minK)}–${formatNumber(range.maxK)} K`
          : ""}
        {interpolation.enabled && range === null
          ? text.interpolation.noRange
          : ""}
      </div>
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
    </div>
  );
};
