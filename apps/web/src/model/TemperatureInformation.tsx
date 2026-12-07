import type { components } from "@seeband/api-client";

import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatNumber, withDecimalComma } from "@/lib/numbers";
import { Subscripted } from "@/lib/subscripts";
import { parameterSymbol } from "@/model/parameters";
import { foundText, ParameterStatusBadge } from "@/model/ParameterStatusBadge";
import type { FoundStatus } from "@/model/resultSummary";
import type { FitState } from "@/session/store";
import { STRINGS } from "@/strings";

type TemperatureRange = components["schemas"]["TemperatureRange"];

const text = STRINGS.results.temperatureInformation;

/** The ranges of a converged fit's assessment, or none. */
export function temperatureRanges(fit: FitState): readonly TemperatureRange[] {
  return fit.status === "done"
    ? (fit.result.diagnostics?.identifiability?.by_temperature ?? [])
    : [];
}

/** × growth to two significant figures, as the screen writes numbers. */
export function growthText(growth: number | null): string {
  if (growth === null) return text.lost;
  return `×${growth >= 10 ? formatNumber(Math.round(growth)) : withDecimalComma(growth.toPrecision(2))}`;
}

/** Shading from none below ×1,25 to full at ×10 and more, on a log scale; none left counts as full. */
export function growthShade(growth: number | null): number {
  if (growth === null) return 1;
  if (growth < 1.25) return 0;
  return Math.min(1, Math.log10(growth));
}

/** A range's edges to three significant figures; the outer ones are the data's own limits. */
function rangeText({
  lower_k: lower,
  upper_k: upper,
}: TemperatureRange): string {
  const edge = (value: number) => formatNumber(Number(value.toPrecision(3)));
  return text.range(edge(lower), edge(upper));
}

/** Not determined at the result: its growths are of an ± that is already larger than its value. */
const UNSET: readonly FoundStatus[] = ["not_determined"];
const FLAGGED: readonly FoundStatus[] = ["not_determined", "weakly_identified"];
const OUT: readonly FoundStatus[] = ["fixed", "held"];

/**
 * Which temperatures determine each parameter of a converged fit: how much each standard error
 * grows without the points of one range, folded until opened and left off paper. Nothing where the
 * fit has no assessment by temperature.
 */
export function TemperatureInformation({ fit }: { fit: FitState }) {
  const ranges = temperatureRanges(fit);
  const first = ranges[0];
  if (first === undefined || fit.status !== "done") {
    return null;
  }
  const statuses: Record<string, FoundStatus | undefined> =
    fit.result.parameter_status ?? {};
  const names = Object.keys(first.error_growth);
  // A parameter at a bound, or taken out by the rank test, holds still in every growth here.
  const missing = Object.entries(statuses).flatMap(([name, status]) =>
    status === undefined || OUT.includes(status) || names.includes(name)
      ? []
      : [`${parameterSymbol(name)} (${foundText(status)})`],
  );
  return (
    <details
      className="mt-3 text-xs print:hidden"
      data-testid="temperature-information"
    >
      <summary className="cursor-pointer font-medium text-foreground">
        {text.title}
      </summary>
      <p className="mt-2 mb-0 text-muted-foreground">{text.note}</p>
      <div
        className="mt-2 overflow-x-auto [&_[data-slot=table-container]]:overflow-visible"
        tabIndex={0}
        role="region"
        aria-label={text.title}
      >
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="sticky left-0 bg-card">
                {text.parameter}
              </TableHead>
              {ranges.map((range) => (
                <TableHead key={range.lower_k} className="text-right">
                  {rangeText(range)}
                  <span className="block font-normal text-muted-foreground">
                    {text.points(range.points)}
                  </span>
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {names.map((name) => {
              const status = statuses[name];
              const unset = status !== undefined && UNSET.includes(status);
              return (
                <TableRow key={name}>
                  <TableHead
                    scope="row"
                    className="sticky left-0 bg-card font-normal text-foreground"
                  >
                    <span className="inline-flex flex-wrap items-center gap-1.5">
                      <Subscripted text={parameterSymbol(name)} />
                      {status !== undefined && FLAGGED.includes(status) && (
                        <ParameterStatusBadge
                          status={{ kind: "found", status }}
                        />
                      )}
                    </span>
                  </TableHead>
                  {ranges.map((range) => {
                    const growth = range.error_growth[name] ?? null;
                    const shade = unset ? 0 : growthShade(growth);
                    return (
                      <TableCell
                        key={range.lower_k}
                        className={`text-right font-mono tabular-nums ${unset ? "text-muted-foreground" : ""}`}
                        style={
                          shade === 0
                            ? undefined
                            : {
                                // Dark text on at most 60 % of the blue stays readable.
                                backgroundColor: `color-mix(in srgb, var(--info-foreground) ${String(Math.round(10 + shade * 50))}%, transparent)`,
                              }
                        }
                      >
                        {growthText(growth)}
                      </TableCell>
                    );
                  })}
                </TableRow>
              );
            })}
            <TableRow>
              <TableHead
                scope="row"
                className="sticky left-0 bg-card font-normal text-muted-foreground"
              >
                {text.share}
              </TableHead>
              {ranges.map((range) => (
                <TableCell
                  key={range.lower_k}
                  className="text-right font-mono text-muted-foreground tabular-nums"
                >
                  {text.percent(Math.round(range.information_share * 100))}
                </TableCell>
              ))}
            </TableRow>
          </TableBody>
        </Table>
      </div>
      {missing.length > 0 && (
        <p className="mt-2 mb-0 text-muted-foreground">
          <Subscripted text={text.missing(missing.join(", "))} />
        </p>
      )}
    </details>
  );
}
