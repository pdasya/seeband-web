import { AlertCircleIcon } from "lucide-react";
import { type ReactNode, useId } from "react";

import { type InterpolationState, useSessionStore } from "@session/store";
import { QUANTITIES, type Quantity } from "@shared/api";
import { formatNumber } from "@shared/lib/numbers";
import { Subscripted } from "@shared/lib/subscripts";
import { Alert, AlertDescription } from "@shared/ui/alert";
import { Switch } from "@shared/ui/switch";
import { STRINGS } from "@strings";

import { useFitRange } from "./use-interpolation";

const { data: text } = STRINGS;

export function flagsOf(
  quantity: Quantity,
  interpolation: Pick<
    InterpolationState,
    "values" | "failed" | "failureReasons"
  >,
): string[] {
  const { symbol } = text.quantities[quantity];
  const flags = text.interpolation.flags;

  if (interpolation.failed.includes(quantity)) {
    const reason = interpolation.failureReasons?.[quantity];

    return [
      `${symbol}: ${reason === undefined ? flags.failed : flags.failedBecause[reason]}`,
    ];
  }
  const interpolated = interpolation.values;
  const result = interpolated[quantity];

  if (result === undefined) {
    return [];
  }
  const messages: string[] = [];

  if (result.values.some((value) => value === null)) {
    messages.push(flags.notFinite);
  }

  if (result.range_limited && result.temperature_k.length > 0) {
    messages.push(
      flags.rangeLimited(
        formatNumber(Math.min(...result.temperature_k)),
        formatNumber(Math.max(...result.temperature_k)),
      ),
    );
  }

  // With no measured point in the window, the polynomial alone sets every value, whether the window
  // lies between measurements or beyond them.
  if (result.measured_points_in_range === 0) {
    messages.push(flags.noMeasuredPoints);
  } else if (result.extrapolated) {
    messages.push(flags.extrapolated);
  }

  if (result.underdetermined) {
    messages.push(flags.underdetermined);
  }

  return messages.map((message) => `${symbol}: ${message}`);
}

export function InterpolationSwitch({ trail }: { trail?: ReactNode } = {}) {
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
}
