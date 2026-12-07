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

function rangeText({
  lower_k: lower,
  upper_k: upper,
}: TemperatureRange): string {
  return text.range(formatNumber(lower), formatNumber(upper));
}

/**
 * Which temperatures determine each parameter of a converged fit: how much each standard error
 * grows without the points of one range, folded until opened. Nothing where the fit has no
 * assessment by temperature.
 */
export function TemperatureInformation({ fit }: { fit: FitState }) {
  const ranges = temperatureRanges(fit);
  const first = ranges[0];
  if (first === undefined) {
    return null;
  }
  const names = Object.keys(first.error_growth);
  return (
    <details className="mt-3 text-xs" data-testid="temperature-information">
      <summary className="cursor-pointer font-medium text-foreground">
        {text.title}
      </summary>
      <p className="mt-2 mb-0 text-muted-foreground">{text.note}</p>
      <div
        className="mt-2 overflow-x-auto"
        tabIndex={0}
        role="region"
        aria-label={text.title}
      >
        <Table aria-label={text.title}>
          <TableHeader>
            <TableRow>
              <TableHead>{text.parameter}</TableHead>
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
            {names.map((name) => (
              <TableRow key={name}>
                <TableCell>
                  <Subscripted text={parameterSymbol(name)} />
                </TableCell>
                {ranges.map((range) => {
                  const growth = range.error_growth[name] ?? null;
                  const shade = growthShade(growth);
                  return (
                    <TableCell
                      key={range.lower_k}
                      className="text-right font-mono tabular-nums"
                      style={
                        shade === 0
                          ? undefined
                          : {
                              backgroundColor: `color-mix(in srgb, var(--info-foreground) ${String(Math.round(12 + shade * 70))}%, transparent)`,
                              ...(shade > 0.45 ? { color: "white" } : {}),
                            }
                      }
                    >
                      {growthText(growth)}
                    </TableCell>
                  );
                })}
              </TableRow>
            ))}
            <TableRow>
              <TableCell className="text-muted-foreground">
                {text.share}
              </TableCell>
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
    </details>
  );
}
