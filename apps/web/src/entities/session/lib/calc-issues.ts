import type { Schema } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { formatNumber } from "@shared/lib/numbers";

import { SESSION_STRINGS } from "../config/strings";

export const issueReason = (code: string): string => {
  const reasons: Record<string, string> = {
    ...SESSION_STRINGS.calculation.reasons,
    ...SESSION_STRINGS.chart.calculationDetails,
  };

  return (
    reasons[code] ?? SESSION_STRINGS.calculation.reasons.calculation_failed
  );
};

/** Temperatures to 0.1 K, with their unit. A semicolon separates them, as a comma is decimal. */
export const issueTemperatures = (temperatures: readonly number[]): string => {
  const unique = [...new Set(temperatures)].sort((a, b) => a - b);
  const shown = (value: number) => formatNumber(Math.round(value * 10) / 10);

  return unique.length <= 8
    ? SESSION_STRINGS.calculation.affectedList(unique.map(shown))
    : SESSION_STRINGS.calculation.affectedRange(
        shown(unique.at(0) ?? 0),
        shown(unique.at(-1) ?? 0),
        unique.length,
      );
};

export const rmseIssueText = (
  result: Schema<"CalcResponse"> | null | undefined,
  quantity: string,
): string | null => {
  const issues = (result?.issues ?? []).filter(
    (issue) => issue.scope === "rmse" && issue.quantity === quantity,
  );

  return issues.length === 0
    ? null
    : issues
        .map(
          (issue) =>
            `${SESSION_STRINGS.calculation.rmseUnavailable(
              SHARED_STRINGS.data.quantities[
                quantity as keyof typeof SHARED_STRINGS.data.quantities
              ]?.symbol ?? quantity,
              issueTemperatures(issue.temperature_k),
            )} ${issueReason(issue.code)}`,
        )
        .join(" ");
};
