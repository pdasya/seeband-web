import { type Quantity } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { formatNumber } from "@shared/lib/numbers";

import { MEASUREMENT_STRINGS } from "../config/strings";
import type { InterpolationState } from "../model/types";

const { data: text } = MEASUREMENT_STRINGS;

export const flagsOf = (
  quantity: Quantity,
  interpolation: Pick<
    InterpolationState,
    "values" | "failed" | "failureReasons"
  >,
): string[] => {
  const { symbol } = SHARED_STRINGS.data.quantities[quantity];
  const flags = text.interpolation.flags;

  if (interpolation.failed.includes(quantity)) {
    const reason = interpolation.failureReasons?.[quantity];

    return [
      `${symbol}: ${reason === undefined ? flags.failed : flags.failedBecause[reason]}`,
    ];
  }
  const result = interpolation.values[quantity];

  if (result === undefined) {
    return [];
  }

  return resultFlags(result).map((message) => `${symbol}: ${message}`);
};

const resultFlags = (
  result: NonNullable<InterpolationState["values"][Quantity]>,
): string[] => {
  const flags = text.interpolation.flags;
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

  return messages;
};
