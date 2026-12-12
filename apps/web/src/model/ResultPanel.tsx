import { ClearResults } from "@/model/ClearResults";
import { rmseIssueText } from "@/model/calcIssues";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { countsIterations } from "@/model/fitRequest";
import { limitedRanges } from "@/model/interpolatedRanges";

import { useModels } from "@/api/queries";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatNumber } from "@/lib/numbers";
import { rmseGaps } from "@/model/liveCurves";
import {
  fitEndNote,
  fitIterations,
  parameterRows,
  quantityMark,
  resultIssues,
  rmseSymbol,
  rmseText,
  type ResultIssue,
} from "@/model/resultSummary";
import { isWarning, ParameterStatusBadge } from "@/model/ParameterStatusBadge";
import { fitModeOf, heldOf, modelLabel } from "@/model/selection";
import { useExport } from "@/model/useExport";
import { ExportButtons } from "@/model/ExportButtons";
import { IterationLog } from "@/model/IterationLog";
import { traceOf } from "@/model/iterationTrace";
import type { LiveCurves } from "@/model/useLiveCurves";
import { QUANTITIES, useSessionStore, type Quantity } from "@/session/store";
import { Panel } from "@/shell/layout";
import { STRINGS } from "@/strings";
import { Subscripted } from "@/lib/subscripts";

const { fit, data: dataText } = STRINGS;

function symbols(quantities: readonly Quantity[]): string {
  return quantities
    .map((quantity) => dataText.quantities[quantity].symbol)
    .join(", ");
}

function Note({ children }: { children: string }) {
  return (
    <p className="mt-3 mb-0 text-xs text-muted-foreground">
      <Subscripted text={children} />
    </p>
  );
}

function Metric({
  label,
  mark,
  detail,
  children,
}: {
  label: string;
  mark?: ReactNode;
  detail?: string;
  children: ReactNode;
}) {
  return (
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
}

function Issues({ issues }: { issues: readonly ResultIssue[] }) {
  return issues.map(({ id, severity, text }) => (
    <Note key={id}>{`${fit.issueSeverity[severity]}: ${text}`}</Note>
  ));
}

/** What the current values give, and what is known about them. */
export function ResultPanel({ live }: { live: LiveCurves }) {
  const { result, error } = live.measured;
  const { data: models } = useModels();
  const selection = useSessionStore((state) => state.selection);
  const parameters = useSessionStore((state) => state.parameters);
  const data = useSessionStore((state) => state.data);
  const interpolation = useSessionStore((state) => state.interpolation);
  const fitState = useSessionStore((state) => state.fit);
  const customBounds = useSessionStore((state) => state.customBounds);
  const held = useSessionStore((state) => state.held);
  const setChartPanel = useSessionStore((state) => state.setChartPanel);
  const panels = useSessionStore((state) => state.chartPanels);
  const exporter = useExport();
  const gaps = rmseGaps(
    { selection, parameters, data, interpolation },
    models?.models,
  );
  const model = models?.models.find(({ id }) => id === selection.model);
  const mode = fitModeOf(model, selection.fitMode);

  const rows = QUANTITIES.flatMap((quantity) => {
    // The hook keeps only the RMSE of the measurements the current request sends.
    const rmse = result?.rmse?.[quantity];
    return rmse === undefined ? [] : [{ quantity, rmse }];
  });
  const issues = resultIssues(mode, {
    fit: fitState.status === "done" ? fitState.result.known_issues : [],
    measured: result?.known_issues ?? [],
    derived: Object.values(live.derived).flatMap(
      ({ result: curves }) => curves?.known_issues ?? [],
    ),
  });
  const explained =
    gaps.noPointsInRange.length > 0 || gaps.notInterpolated.length > 0;
  const iterative =
    mode?.iterative === true && countsIterations(fitState, selection);
  const iterations = fitIterations(fitState);
  const endNote = fitEndNote(fitState, mode?.max_iterations ?? null);
  const table =
    mode === undefined
      ? []
      : parameterRows(
          mode,
          selection.scattering,
          parameters[mode.id],
          fitState,
          customBounds[mode.id],
          heldOf(held, mode),
          selection,
        );
  const { minTemperatureK: minK, maxTemperatureK: maxK } = selection;
  const subtitle = [
    model === undefined ? undefined : modelLabel(model.id, selection.bands),
    selection.scattering,
    minK === null || maxK === null
      ? null
      : fit.rangeSummary(formatNumber(minK), formatNumber(maxK)),
    ...(mode === undefined
      ? []
      : limitedRanges(interpolation, mode.quantities)
    ).map(({ quantity, minK: low, maxK: high }) =>
      fit.limitedRangeSummary(
        dataText.quantities[quantity].symbol,
        formatNumber(low),
        formatNumber(high),
      ),
    ),
  ]
    .filter((part) => part !== null && part !== undefined)
    .join(" · ");

  // μ goes on the first chart without a measured quantity, and a chart that shows it already stays.
  const openMoreGraphs = () => {
    if (!panels.includes("chemical_potential")) {
      const free = panels.findIndex(
        (tab) => !(QUANTITIES as readonly string[]).includes(tab),
      );
      setChartPanel(
        free === -1 ? panels.length - 1 : free,
        "chemical_potential",
      );
    }
    document.getElementById("charts")?.scrollIntoView({ block: "nearest" });
  };

  return (
    <Panel
      title={fit.result}
      {...(subtitle === "" ? {} : { subtitle })}
      action={<ClearResults />}
    >
      {rows.length === 0 && !gaps.hasData && <Note>{fit.noRmse}</Note>}
      {rows.length === 0 && gaps.hasData && !explained && error !== null && (
        <Note>{fit.rmseFailed}</Note>
      )}
      {(rows.length > 0 || iterative) && (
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
          {iterative && (
            <Metric
              label={fit.iterations}
              {...(mode?.max_iterations === undefined ||
              mode.max_iterations === null
                ? {}
                : { detail: fit.iterationLimit(mode.max_iterations) })}
            >
              {iterations ?? fit.noIterations}
            </Metric>
          )}
        </dl>
      )}
      {QUANTITIES.map((quantity) => {
        const issue = rmseIssueText(result, quantity);
        return issue === null ? null : (
          <Note key={`rmse:${quantity}`}>{issue}</Note>
        );
      })}
      {/* Only an RMSE shown can be outdated; with no data there is none. */}
      {rows.length > 0 && live.measured.stale === true && (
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
      <Issues issues={issues.filter(({ place }) => place === "curves")} />
      {endNote !== null && <Note>{endNote}</Note>}
      {table.length > 0 && (
        <div className="mt-3">
          <Table aria-label={fit.parameterTable}>
            <TableHeader>
              <TableRow>
                <TableHead>{fit.columns.parameter}</TableHead>
                <TableHead className="text-right">
                  {fit.columns.value}
                </TableHead>
                <TableHead className="text-right">
                  {fit.columns.bounds}
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {table.map((row) => (
                <TableRow key={row.name}>
                  <TableCell>
                    <span className="inline-flex flex-wrap items-center gap-1.5">
                      <Subscripted text={row.symbol} />
                      {/* Only what says something is wrong with a value, as the panel is narrow. A
                          bound is marked from the result's bounds too, for a server that sends no
                          statuses. */}
                      {isWarning(row.status) ? (
                        <ParameterStatusBadge status={row.status} />
                      ) : (
                        row.atBound && (
                          <Badge variant="outline">{fit.atBound}</Badge>
                        )
                      )}
                    </span>
                  </TableCell>
                  <TableCell className="text-right font-mono">
                    {row.value}
                  </TableCell>
                  <TableCell className="text-right font-mono text-muted-foreground">
                    {row.bounds}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      {table.some(({ atBound }) => atBound) && <Note>{fit.atBoundNote}</Note>}
      {table.some(({ status }) => status.kind === "found") && (
        <Note>{STRINGS.results.uncertaintyNote}</Note>
      )}
      <Issues issues={issues.filter(({ place }) => place === "fit")} />
      <IterationLog trace={traceOf(fitState)} mode={mode} />
      <div className="mt-4 flex flex-wrap gap-2">
        <Button variant="secondary" onClick={openMoreGraphs}>
          {fit.moreGraphs}
        </Button>
        <Button variant="outline" asChild>
          <Link to="/results">{fit.openResults}</Link>
        </Button>
        <ExportButtons exporter={exporter} />
      </div>
      {exporter.failed && (
        <p role="alert" className="mt-2 mb-0 text-xs text-destructive">
          {STRINGS.export.failed}
        </p>
      )}
    </Panel>
  );
}
