import { AlertTriangleIcon } from "lucide-react";

import { offsetSymbol, searchedBand, searchedBands } from "@entities/fit-model";
import {
  engineReport,
  type FitState,
  searchFacts,
  SESSION_STRINGS,
  solutionTable,
  uncertainties,
} from "@entities/session";
import type { Schema } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { formatNumber } from "@shared/lib/numbers";
import { Subscripted } from "@shared/lib/subscripts";
import { Panel } from "@shared/ui/layout";

import { SolutionNotes, type Solutions, SolutionTable } from "./solution-table";

const text = SESSION_STRINGS.results.engine;

const Summary = ({ children }: { children: string }) => (
  <div
    role="note"
    className="mt-3 flex gap-2.5 rounded-lg border border-warning-border bg-warning-background px-3 py-2.5 text-[13px] text-warning-foreground"
  >
    <AlertTriangleIcon className="mt-0.5 size-4 flex-none" aria-hidden="true" />
    <p className="m-0">
      <Subscripted text={children} />
    </p>
  </div>
);

/**
 * Why no other solution is shown: none found, or the grid of bands kept none. Null where a net's
 * search has no range in the table to point to, as only the result is inside the χ² window.
 */
const noneText = (
  report: NonNullable<ReturnType<typeof engineReport>>,
  deltaChi2: string,
  ranges: ReadonlyMap<string, unknown>,
): string | null => {
  const { nested } = report;

  if (nested === null || nested === undefined) {
    return text.none(deltaChi2, report.starts_refined);
  }

  if (
    nested.search === "net" &&
    nested.band_2_kept &&
    !Object.keys(nested.searched).some((name) => ranges.has(name))
  ) {
    return null;
  }
  const reason = nested.open_reason?.reason;

  // The end note names that layout, which lies outside the range or fits better.
  if (reason === "equal_fit_elsewhere" || reason === "lower_fit_found") {
    return null;
  }

  return (nested.bands ?? 2) === 3
    ? text.noneGrids(
        searchedBands(nested),
        nested.bands_kept ?? [],
        nested.settled !== false,
      )
    : (nested.search === "net" ? text.noneNet : text.noneGrid)(
        nested.band_2_kept,
        searchedBand(nested),
        offsetSymbol(nested),
      );
};

const Others = ({ table, others }: { table: Solutions; others: number }) => {
  const varying = table.rows.filter(({ varies }) => varies);
  const statuses = new Set(table.columns.map(({ status }) => status));

  return (
    <>
      <Summary>
        {varying.length > 0
          ? text.varies(others, varying.map((row) => row.symbol).join(", "))
          : text.agree(others)}
      </Summary>
      <SolutionTable table={table} />
      <SolutionNotes varies={varying.length > 0} statuses={statuses} />
    </>
  );
};

const SearchFacts = ({
  facts,
}: {
  facts: readonly { label: string; value: string }[];
}) => (
  <dl className="m-0 mt-4 grid grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-x-5 gap-y-2 text-[13px]">
    {facts.map(({ label, value }) => (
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
);

export const OtherSolutions = ({
  fit,
  mode,
  scattering,
  interpolated = false,
}: {
  fit: FitState;
  mode: Schema<"FitModeResponse">;
  scattering: string | null;
  /** The fit used interpolated data, so its χ² per quantity tests nothing. */
  interpolated?: boolean;
}) => {
  const report = engineReport(fit);
  const table = solutionTable(fit, mode, scattering);

  if (report === null || table === null) {
    return null;
  }
  // A quantity the app does not know shows by its name, so that the page still renders.
  const known: Record<string, { symbol: string } | undefined> =
    SHARED_STRINGS.data.quantities;
  const symbol = (quantity: string) => known[quantity]?.symbol ?? quantity;
  // Scaled by χ²/dof when the residuals exceed the stated errors, so it is rarely a round number.
  const deltaChi2 = formatNumber(Number(report.delta_chi2.toPrecision(3)));
  const others = table.columns.length - 1;
  const none = noneText(
    report,
    deltaChi2,
    uncertainties(fit, mode, scattering),
  );

  return (
    <Panel title={text.title} subtitle={text.subtitle(deltaChi2)}>
      {report.multistart_incomplete === true && (
        <Summary>{text.incomplete}</Summary>
      )}
      {others > 0 && <Others table={table} others={others} />}
      {others === 0 && none !== null && (
        <p className="m-0 mt-3 text-[13px]">{none}</p>
      )}
      <SearchFacts facts={searchFacts(report, symbol, interpolated)} />
    </Panel>
  );
};
