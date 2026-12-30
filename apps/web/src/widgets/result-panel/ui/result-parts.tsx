import type { ReactNode } from "react";

import { type fitModeOf } from "@entities/fit-model";
import {
  type fitIterations,
  isWarning,
  type LiveCurves,
  type parameterRows,
  ParameterStatusBadge,
  quantityMark,
  type ResultIssue,
  type rmseGaps,
  rmseIssueText,
  rmseSymbol,
  rmseText,
  SESSION_STRINGS,
  type SessionState,
} from "@entities/session";
import { QUANTITIES, type Quantity } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { Subscripted } from "@shared/lib/subscripts";
import { Badge } from "@shared/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@shared/ui/table";

import { type rmseRows } from "../lib/result-summary";

const { fit } = SESSION_STRINGS;
const { data: dataText } = SHARED_STRINGS;

type Gaps = ReturnType<typeof rmseGaps>;
type Rows = ReturnType<typeof rmseRows>;
type ParameterRow = ReturnType<typeof parameterRows>[number];

const symbols = (quantities: readonly Quantity[]): string =>
  quantities.map((quantity) => dataText.quantities[quantity].symbol).join(", ");

export const Note = ({ children }: { children: string }) => (
  <p className="mt-3 mb-0 text-xs text-muted-foreground">
    <Subscripted text={children} />
  </p>
);

const Metric = ({
  label,
  mark,
  detail,
  children,
}: {
  label: string;
  mark?: ReactNode;
  detail?: string;
  children: ReactNode;
}) => (
  <div className="min-w-0 rounded-lg border px-3 py-2.5">
    <dt className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
      <Subscripted text={label} />
      {mark}
    </dt>
    <dd className="m-0 text-base font-semibold tabular-nums">{children}</dd>
    {detail !== undefined && (
      <dd className="m-0 text-[11px] text-muted-foreground">
        <Subscripted text={detail} />
      </dd>
    )}
  </div>
);

export const Issues = ({ issues }: { issues: readonly ResultIssue[] }) =>
  issues.map(({ id, severity, text }) => (
    <Note key={id}>{`${fit.issueSeverity[severity]}: ${text}`}</Note>
  ));

/** Why no RMSE shows, before any is there. */
export const NoRmseNotes = ({
  rows,
  gaps,
  failed,
}: {
  rows: Rows;
  gaps: Gaps;
  failed: boolean;
}) => {
  const explained =
    gaps.noPointsInRange.length > 0 || gaps.notInterpolated.length > 0;

  return (
    <>
      {rows.length === 0 && !gaps.hasData && <Note>{fit.noRmse}</Note>}
      {rows.length === 0 && gaps.hasData && !explained && failed && (
        <Note>{fit.rmseFailed}</Note>
      )}
    </>
  );
};

const IterationsMetric = ({
  mode,
  iterations,
}: {
  mode: ReturnType<typeof fitModeOf>;
  iterations: ReturnType<typeof fitIterations>;
}) => (
  <Metric
    label={fit.iterations}
    {...(mode?.max_iterations === undefined || mode.max_iterations === null
      ? {}
      : { detail: fit.iterationLimit(mode.max_iterations) })}
  >
    {iterations ?? fit.noIterations}
  </Metric>
);

export const Metrics = ({
  rows,
  issues,
  data,
  iterations,
}: {
  rows: Rows;
  issues: readonly ResultIssue[];
  data: SessionState["data"];
  /** Undefined while the fit counts no iterations. */
  iterations: Parameters<typeof IterationsMetric>[0] | undefined;
}) => (
  <dl className="mt-3 mb-0 grid grid-cols-[repeat(auto-fit,minmax(110px,1fr))] gap-2">
    {rows.map(({ quantity, rmse }) => {
      const mark = quantityMark(issues, quantity);

      return (
        <Metric
          key={quantity}
          label={`${fit.rmse}, ${rmseSymbol(quantity, data)}`}
          mark={
            mark !== null && (
              <Badge variant="outline">{fit.issueMark[mark]}</Badge>
            )
          }
        >
          {rmseText(rmse)}
        </Metric>
      );
    })}
    {iterations !== undefined && <IterationsMetric {...iterations} />}
  </dl>
);

export const RmseNotes = ({
  measured,
  rows,
  gaps,
}: {
  measured: LiveCurves["measured"];
  rows: Rows;
  gaps: Gaps;
}) => (
  <>
    {QUANTITIES.map((quantity) => {
      const issue = rmseIssueText(measured.result, quantity);

      return issue === null ? null : (
        <Note key={`rmse:${quantity}`}>{issue}</Note>
      );
    })}
    {/* Only an RMSE shown can be outdated; with no data there is none. */}
    {rows.length > 0 && measured.stale === true && (
      <Note>{fit.rmseOutdated}</Note>
    )}
    {gaps.noPointsInRange.length > 0 && (
      <Note>{`${symbols(gaps.noPointsInRange)}: ${fit.noPointsInRange}`}</Note>
    )}
    {gaps.notInterpolated.length > 0 && (
      <Note>{`${symbols(gaps.notInterpolated)}: ${fit.notInterpolated}`}</Note>
    )}
    {gaps.zerosLeftOut.length > 0 && (
      <Note>{`${symbols(gaps.zerosLeftOut)}: ${fit.zerosLeftOut}`}</Note>
    )}
  </>
);

const ParameterTableRow = ({ row }: { row: ParameterRow }) => (
  <TableRow>
    <TableCell>
      <span className="inline-flex flex-wrap items-center gap-1.5">
        <Subscripted text={row.symbol} />
        {/* Only what says something is wrong with a value, as the panel is narrow. A
            bound is marked from the result's bounds too, for a server that sends no
            statuses. */}
        {isWarning(row.status) ? (
          <ParameterStatusBadge status={row.status} />
        ) : (
          row.atBound && <Badge variant="outline">{fit.atBound}</Badge>
        )}
      </span>
    </TableCell>
    <TableCell className="text-right font-mono">{row.value}</TableCell>
    <TableCell className="text-right font-mono text-muted-foreground">
      {row.status.kind === "derived" ? fit.derived : row.bounds}
    </TableCell>
  </TableRow>
);

export const ParameterTable = ({
  table,
}: {
  table: readonly ParameterRow[];
}) => (
  <>
    {table.length > 0 && (
      <div className="mt-3">
        <Table aria-label={fit.parameterTable}>
          <TableHeader>
            <TableRow>
              <TableHead>{fit.columns.parameter}</TableHead>
              <TableHead className="text-right">{fit.columns.value}</TableHead>
              <TableHead className="text-right">{fit.columns.bounds}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {table.map((row) => (
              <ParameterTableRow key={row.name} row={row} />
            ))}
          </TableBody>
        </Table>
      </div>
    )}
    {table.some(({ atBound }) => atBound) && <Note>{fit.atBoundNote}</Note>}
    {table.some(({ status }) => status.kind === "found") && (
      <Note>{SESSION_STRINGS.results.uncertaintyNote}</Note>
    )}
  </>
);
