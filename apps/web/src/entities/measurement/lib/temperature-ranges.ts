import { QUANTITIES, type Quantity } from "@shared/api";

import type { SessionData } from "../model/types";

/** In K as the server read it. */
export interface TemperatureRange {
  min_temperature_k: number;
  max_temperature_k: number;
}

/** T ranges about 273.15 K apart at both ends, as °C read as K gives. */
export interface RangeMismatch {
  lower: Quantity;
  higher: Quantity;
}

const CELSIUS_OFFSET_K = 273.15;
/**
 * Set points round, so both ends may miss 273.15 K by this. Ranges that only meet differ more at
 * one end: 2–300 K beside 300–573 K are 298 K and 273 K apart.
 */
const SHIFT_TOLERANCE_K = 10;

function isOffset(difference: number): boolean {
  return Math.abs(difference - CELSIUS_OFFSET_K) <= SHIFT_TOLERANCE_K;
}

function lowerOf(a: TemperatureRange, b: TemperatureRange): "a" | "b" | null {
  const shiftedBy = (low: TemperatureRange, high: TemperatureRange) =>
    isOffset(high.min_temperature_k - low.min_temperature_k) &&
    isOffset(high.max_temperature_k - low.max_temperature_k);

  if (shiftedBy(a, b)) {
    return "a";
  }

  return shiftedBy(b, a) ? "b" : null;
}

/** A hint, not a check: nothing is changed, and only a user knows which T is right. */
export function temperatureMismatches(
  ranges: Partial<Record<Quantity, TemperatureRange>>,
): RangeMismatch[] {
  const loaded = QUANTITIES.filter(
    (quantity) => ranges[quantity] !== undefined,
  );

  return loaded.flatMap((first, index) =>
    loaded.slice(index + 1).flatMap((second) => {
      const a = ranges[first];
      const b = ranges[second];
      const lower = a && b ? lowerOf(a, b) : null;

      if (lower === null) {
        return [];
      }

      return [
        lower === "a"
          ? { lower: first, higher: second }
          : { lower: second, higher: first },
      ];
    }),
  );
}

export function sessionMismatches(
  data: Partial<Record<Quantity, Pick<SessionData, "measurement">>>,
): RangeMismatch[] {
  return temperatureMismatches(
    Object.fromEntries(
      QUANTITIES.flatMap((quantity) => {
        const measurement = data[quantity]?.measurement;

        return measurement === undefined ? [] : [[quantity, measurement]];
      }),
    ),
  );
}
