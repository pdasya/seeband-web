import { TriangleAlertIcon } from "lucide-react";

import {
  loadedAs,
  MEASUREMENT_STRINGS,
  sessionMismatches,
  type TemperatureRange,
} from "@entities/measurement";
import { useSessionStore } from "@entities/session";
import type { QUANTITIES } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { formatNumber } from "@shared/lib/numbers";
import { Subscripted } from "@shared/lib/subscripts";
import { Alert, AlertDescription, AlertTitle } from "@shared/ui/alert";

const { data: text } = MEASUREMENT_STRINGS;

function rangeText({
  min_temperature_k: low,
  max_temperature_k: high,
}: TemperatureRange) {
  return `${formatNumber(low)}–${formatNumber(high)} K`;
}

export function TemperatureRangeWarning({ className }: { className?: string }) {
  const data = useSessionStore((state) => state.data);
  const mismatches = sessionMismatches(data);

  if (mismatches.length === 0) {
    return null;
  }
  const named = (quantity: (typeof QUANTITIES)[number]) => {
    const entry = data[quantity];
    const symbol =
      SHARED_STRINGS.data.quantities[loadedAs(quantity, entry)].symbol;

    return entry === undefined
      ? symbol
      : `${symbol} (${rangeText(entry.measurement)})`;
  };

  return (
    <Alert className={className}>
      <TriangleAlertIcon aria-hidden="true" />
      <AlertTitle>{text.temperatureRanges.title}</AlertTitle>
      <AlertDescription>
        <ul className="m-0 list-none p-0">
          {mismatches.map(({ lower, higher }) => (
            <li key={`${lower}-${higher}`}>
              <Subscripted
                text={text.temperatureRanges.shifted(
                  named(lower),
                  named(higher),
                  SHARED_STRINGS.data.quantities[loadedAs(lower, data[lower])]
                    .symbol,
                )}
              />
            </li>
          ))}
        </ul>
      </AlertDescription>
    </Alert>
  );
}
