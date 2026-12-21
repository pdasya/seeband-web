import { useId, useState } from "react";

import { SESSION_STRINGS, useSessionStore } from "@entities/session";
import { formatNumber, parseNumber } from "@shared/lib/numbers";
import { Input } from "@shared/ui/input";

const { chart: text } = SESSION_STRINGS;

/** The highest temperature the doping sweep takes, as the server limits it. */
const SWEEP_MAX_K = 5000;

/** Keyed by the temperature, so that a new one from elsewhere starts a new draft. */
export const SweepTemperatureField = ({
  temperatureK,
}: {
  temperatureK: number;
}) => {
  const setTemperature = useSessionStore((state) => state.setSweepTemperature);
  const [draft, setDraft] = useState(formatNumber(temperatureK));
  const [invalid, setInvalid] = useState(false);
  const errorId = useId();
  const commit = () => {
    const value = parseNumber(draft);

    if (value === null || value <= 0 || value > SWEEP_MAX_K) {
      setInvalid(true);

      return;
    }
    setInvalid(false);

    if (value !== temperatureK) {
      setTemperature(value);
    }
  };

  return (
    <label className="flex flex-none items-center gap-1 text-xs text-muted-foreground">
      <span aria-hidden="true">{text.sweepTemperature}</span>
      <Input
        className="h-7 w-16 px-2 text-[13px]"
        inputMode="decimal"
        autoComplete="off"
        aria-label={text.sweepTemperatureLabel}
        aria-invalid={invalid}
        aria-describedby={errorId}
        title={invalid ? text.sweepTemperatureInvalid : undefined}
        value={draft}
        onChange={(event) => {
          setDraft(event.target.value);
          setInvalid(false);
        }}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === "Enter") {
            commit();
          }

          if (event.key === "Escape") {
            setDraft(formatNumber(temperatureK));
            setInvalid(false);
          }
        }}
      />
      <span aria-hidden="true">{text.sweepTemperatureUnit}</span>
      {/* Always there, so that a screen reader hears the reason when it comes; the chart keeps
          its temperature meanwhile. */}
      <span id={errorId} role="status" className="sr-only">
        {invalid ? text.sweepTemperatureInvalid : ""}
      </span>
    </label>
  );
};
