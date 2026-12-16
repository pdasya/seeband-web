import { AlertTriangleIcon } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatNumber } from "@/lib/numbers";
import { Subscripted } from "@/lib/subscripts";
import {
  engineReport,
  searchFacts,
  solutionTable,
} from "@/model/engineSummary";
import type { FitModeDescription } from "@/model/selection";
import type { FitState } from "@/session/store";
import { Panel } from "@/shell/layout";
import { offsetSymbol, searchedBand, searchedBands } from "@/model/nestedBands";
import { STRINGS } from "@/strings";

const text = STRINGS.results.engine;

function Summary({ children }: { children: string }) {
  return (
    <div
      role="note"
      className="mt-3 flex gap-2.5 rounded-lg border border-warning-border bg-warning-background px-3 py-2.5 text-[13px] text-warning-foreground"
    >
      <AlertTriangleIcon
        className="mt-0.5 size-4 flex-none"
        aria-hidden="true"
      />
      <p className="m-0">
        <Subscripted text={children} />
      </p>
    </div>
  );
}

/**
 * The other minima the shared fit engine found within Δχ² of the best, side by side with it, the
 * parameters that differ between them, and how the search went. Nothing for any other fit.
 */
export function OtherSolutions({
  fit,
  mode,
  scattering,
  interpolated = false,
}: {
  fit: FitState;
  mode: FitModeDescription;
  scattering: string | null;
  /** The fit used interpolated data, so its χ² per quantity tests nothing. */
  interpolated?: boolean;
}) {
  const report = engineReport(fit);
  const table = solutionTable(fit, mode, scattering);
  if (report === null || table === null) {
    return null;
  }
  // A quantity the app does not know shows by its name, so that the page still renders.
  const known: Record<string, { symbol: string } | undefined> =
    STRINGS.data.quantities;
  const symbol = (quantity: string) => known[quantity]?.symbol ?? quantity;
  // Scaled by χ²/dof when the residuals exceed the stated errors, so it is rarely a round number.
  const deltaChi2 = formatNumber(Number(report.delta_chi2.toPrecision(3)));
  const others = table.columns.length - 1;
  const varying = table.rows.filter(({ varies }) => varies);
  const statuses = new Set(table.columns.map(({ status }) => status));
  return (
    <Panel title={text.title} subtitle={text.subtitle(deltaChi2)}>
      {report.multistart_incomplete === true && (
        <Summary>{text.incomplete}</Summary>
      )}
      {others === 0 ? (
        <p className="m-0 mt-3 text-[13px]">
          {report.nested !== null && report.nested !== undefined
            ? (report.nested.bands ?? 2) === 3
              ? text.noneGrids(
                  searchedBands(report.nested),
                  report.nested.bands_kept ?? [],
                  report.nested.settled !== false,
                )
              : text.noneGrid(
                  report.nested.band_2_kept,
                  searchedBand(report.nested),
                  offsetSymbol(report.nested),
                )
            : text.none(deltaChi2, report.starts_refined)}
        </p>
      ) : (
        <>
          <Summary>
            {varying.length > 0
              ? text.varies(others, varying.map((row) => row.symbol).join(", "))
              : text.agree(others)}
          </Summary>
          <div className="mt-3">
            <Table aria-label={text.table}>
              <TableHeader>
                <TableRow>
                  <TableHead>{text.parameter}</TableHead>
                  {table.columns.map((column) => (
                    <TableHead key={column.label} className="text-right">
                      <div className="flex flex-col items-end gap-1 py-1">
                        <span className="font-semibold text-foreground">
                          {column.label}
                        </span>
                        <span className="font-mono text-xs">
                          <Subscripted text={column.chi2} />
                        </span>
                        <Badge
                          variant={
                            column.status === "exact_twin"
                              ? "info"
                              : column.status === "refined"
                                ? "neutral"
                                : "warning"
                          }
                        >
                          {`${text.statuses[column.status]} · ${column.start}`}
                        </Badge>
                      </div>
                    </TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {table.rows.map((row) => (
                  <TableRow
                    key={row.name}
                    data-varies={row.varies ? "" : undefined}
                    className={
                      row.varies
                        ? "bg-warning-background hover:bg-warning-background"
                        : undefined
                    }
                  >
                    <TableCell className="font-medium">
                      <Subscripted text={row.symbol} />
                      {row.unit !== "" && (
                        <span className="font-normal text-muted-foreground">
                          {`, ${row.unit}`}
                        </span>
                      )}
                      {row.varies && (
                        <span className="sr-only">{`, ${text.differs}`}</span>
                      )}
                    </TableCell>
                    {row.values.map((value, at) => (
                      <TableCell
                        key={table.columns[at]?.label ?? at}
                        className="text-right font-mono"
                      >
                        {value}
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <div className="mt-2 flex flex-col gap-1 text-xs text-muted-foreground">
            {varying.length > 0 && (
              <p className="m-0">
                <span className="mr-1.5 rounded border border-warning-border bg-warning-background px-1.5 text-warning-badge-foreground">
                  {text.legendVaries}
                </span>
                {text.legendVariesText}
              </p>
            )}
            {statuses.has("exact_twin") && (
              <p className="m-0">
                <Subscripted text={text.exactTwinNote} />
              </p>
            )}
            {(statuses.has("stalled") || statuses.has("cut_short")) && (
              <p className="m-0">
                <Subscripted text={text.cutShortNote} />
              </p>
            )}
            {statuses.has("not_refined") && (
              <p className="m-0">
                <Subscripted text={text.notRefinedNote} />
              </p>
            )}
          </div>
        </>
      )}
      <dl className="m-0 mt-4 grid grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-x-5 gap-y-2 text-[13px]">
        {searchFacts(report, symbol, interpolated).map(({ label, value }) => (
          <div key={label} className="flex min-w-0 flex-col">
            <dt className="text-xs text-muted-foreground">
              <Subscripted text={label} />
            </dt>
            <dd className="m-0 tabular-nums">
              <Subscripted text={value} />
            </dd>
          </div>
        ))}
      </dl>
    </Panel>
  );
}
