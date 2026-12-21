import type { components } from "@seeband/api-client";

import { parameterSymbol } from "@entities/fit-model";
import {
  type FitState,
  type FoundStatus,
  foundText,
  ParameterStatusBadge,
  SESSION_STRINGS,
} from "@entities/session";
import { formatNumber, withDecimalComma } from "@shared/lib/numbers";
import { Subscripted } from "@shared/lib/subscripts";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@shared/ui/table";

type TemperatureRange = components["schemas"]["TemperatureRange"];

const text = SESSION_STRINGS.results.temperatureInformation;

const temperatureRanges = (fit: FitState): readonly TemperatureRange[] =>
  fit.status === "done"
    ? (fit.result.diagnostics?.identifiability?.by_temperature ?? [])
    : [];

export const growthText = (growth: number | null): string => {
  if (growth === null) {
    return text.lost;
  }

  return `×${growth >= 10 ? formatNumber(Math.round(growth)) : withDecimalComma(growth.toPrecision(2))}`;
};

/** Shading from none below ×1,25 to full at ×10 and more, on a log scale; none left counts as full. */
export const growthShade = (growth: number | null): number => {
  if (growth === null) {
    return 1;
  }

  if (growth < 1.25) {
    return 0;
  }

  return Math.min(1, Math.log10(growth));
};

/** A range's edges to three significant figures; the outer ones are the data's own limits. */
const rangeText = ({
  lower_k: lower,
  upper_k: upper,
}: TemperatureRange): string => {
  const edge = (value: number) => formatNumber(Number(value.toPrecision(3)));

  return text.range(edge(lower), edge(upper));
};

/** Not determined at the result: its growths are of an ± that is already larger than its value. */
const UNSET: readonly FoundStatus[] = ["not_determined"];
const FLAGGED: readonly FoundStatus[] = ["not_determined", "weakly_identified"];
const OUT: readonly FoundStatus[] = ["fixed", "held"];

// A parameter at a bound, or taken out by the rank test, holds still in every growth here.
const missingParameters = (
  statuses: Record<string, FoundStatus | undefined>,
  names: readonly string[],
): readonly string[] =>
  Object.entries(statuses).flatMap(([name, status]) =>
    status === undefined || OUT.includes(status) || names.includes(name)
      ? []
      : [`${parameterSymbol(name)} (${foundText(status)})`],
  );

const GrowthCell = ({
  growth,
  unset,
}: {
  growth: number | null;
  unset: boolean;
}) => {
  const shade = unset ? 0 : growthShade(growth);

  return (
    <TableCell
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
};

const GrowthRow = ({
  name,
  status,
  ranges,
}: {
  name: string;
  status: FoundStatus | undefined;
  ranges: readonly TemperatureRange[];
}) => {
  const unset = status !== undefined && UNSET.includes(status);

  return (
    <TableRow>
      <TableHead
        scope="row"
        className="sticky left-0 bg-card font-normal text-foreground"
      >
        <span className="inline-flex flex-wrap items-center gap-1.5">
          <Subscripted text={parameterSymbol(name)} />
          {status !== undefined && FLAGGED.includes(status) && (
            <ParameterStatusBadge status={{ kind: "found", status }} />
          )}
        </span>
      </TableHead>
      {ranges.map((range) => (
        <GrowthCell
          key={range.lower_k}
          growth={range.error_growth[name] ?? null}
          unset={unset}
        />
      ))}
    </TableRow>
  );
};

const ShareRow = ({ ranges }: { ranges: readonly TemperatureRange[] }) => (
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
);

const RangeTable = ({
  ranges,
  names,
  statuses,
}: {
  ranges: readonly TemperatureRange[];
  names: readonly string[];
  statuses: Record<string, FoundStatus | undefined>;
}) => (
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
      {names.map((name) => (
        <GrowthRow
          key={name}
          name={name}
          status={statuses[name]}
          ranges={ranges}
        />
      ))}
      <ShareRow ranges={ranges} />
    </TableBody>
  </Table>
);

/** How much each standard error grows without one range's points; folded, and left off paper. */
export const TemperatureInformation = ({ fit }: { fit: FitState }) => {
  const ranges = temperatureRanges(fit);
  const first = ranges[0];

  if (first === undefined || fit.status !== "done") {
    return null;
  }
  const statuses: Record<string, FoundStatus | undefined> =
    fit.result.parameter_status ?? {};
  const names = Object.keys(first.error_growth);
  const missing = missingParameters(statuses, names);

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
        <RangeTable ranges={ranges} names={names} statuses={statuses} />
      </div>
      {missing.length > 0 && (
        <p className="mt-2 mb-0 text-muted-foreground">
          <Subscripted text={text.missing(missing.join(", "))} />
        </p>
      )}
    </details>
  );
};
