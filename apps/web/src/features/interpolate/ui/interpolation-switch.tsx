import { type ReactNode, useId } from "react";

import { flagsOf, MEASUREMENT_STRINGS } from "@entities/measurement";
import { useSessionStore } from "@entities/session";
import { QUANTITIES } from "@shared/api";
import { Switch } from "@shared/ui/switch";

import { useFitRange } from "../model/use-interpolation";
import {
  InterpolationAlerts,
  InterpolationStatus,
} from "./interpolation-notes";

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
      <InterpolationStatus interpolation={interpolation} range={range} />
      <InterpolationAlerts interpolation={interpolation} flags={flags} />
    </div>
  );
};
