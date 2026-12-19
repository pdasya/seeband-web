import { ClearResults } from "@/model/ClearResults";
import { rmseIssueText } from "@/model/calcIssues";
import {
  DownloadIcon,
  InfoIcon,
  LoaderCircleIcon,
  PrinterIcon,
} from "lucide-react";
import { useId, useMemo, useRef, type ReactNode } from "react";
import { Link } from "react-router";
import { countsIterations } from "@/model/fitRequest";
import { limitedRanges } from "@/model/interpolatedRanges";

import { useModels } from "@/api/queries";
import {
  chartFileName,
  SaveImageButton,
  TransportChart,
} from "@/charts/TransportChart";
import type { DopingSweepResponse } from "@/api/client";
import { chartCsv, hasNumbers } from "@/model/chartData";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { noticeText } from "@/data/DemoNotice";
import { formatNumber } from "@/lib/numbers";
import {
  beyondFitRange,
  failureText,
  SweepTemperatureField,
} from "@/model/ChartGrid";
import {
  bandGapForTab,
  chartTabView,
  derivedKind,
  drawsMeasuredCurves,
  ENERGY_IN_K,
  PAIRED_POINT_TABS,
  SWEEP_TABS,
} from "@/model/chartTabs";
import { heldForFit } from "@/model/explicitDpb";
import { fitLog, type LogStep } from "@/model/fitLog";
import { fitBadge } from "@/model/fitStatus";
import {
  fitEndNote,
  fitIterations,
  hasFittedValues,
  resultIssues,
  resultRows,
  rmseSymbol,
  rmseText,
} from "@/model/resultSummary";
import { ParameterStatusBadge } from "@/model/ParameterStatusBadge";
import { OtherSolutions } from "@/model/OtherSolutions";
import {
  engineReport,
  fitChi2,
  fitInterpolated,
  twoStepNote,
  uncertainties,
} from "@/model/engineSummary";
import { compositionBands, isComposition } from "@/model/composition";
import type { Selection } from "@/session/store";
import { unitSummary } from "@/model/runRecord";
import {
  fitModeOf,
  modelLabel,
  type FitModeDescription,
} from "@/model/selection";
import { ExportButtons } from "@/model/ExportButtons";
import { useExport } from "@/model/useExport";
import { ReportCharts, ReportHeader, useReport } from "@/pages/Report";
import { RunComparison } from "@/pages/RunComparison";
import { useResultCurves, type LiveCalc } from "@/model/useLiveCurves";
import { QUANTITIES, useSessionStore, type ChartTab } from "@/session/store";
import { PageHeading, Panel } from "@/shell/layout";
import { StatusBadge } from "@/shell/StatusBadge";
import { TemperatureInformation } from "@/model/TemperatureInformation";
import { sampleName } from "@/data/sampleName";
import { STRINGS } from "@/strings";
import { plainSubscripts, Subscripted } from "@/lib/subscripts";

const {
  results: text,
  fit: fitText,
  data: dataText,
  model: modelText,
  chart: chartText,
  export: exportText,
  report: reportText,
} = STRINGS;

type Exporter = ReturnType<typeof useExport>;

function scatteringName(id: string): string {
  const known: Record<string, string> = modelText.scatteringNames;
  return known[id] ?? id;
}

function Kpi({
  label,
  value,
  detail,
}: {
  label: string;
  value: ReactNode;
  detail?: string;
}) {
  return (
    <div className="min-w-0 flex-[1_1_180px] rounded-xl border bg-card px-4 py-3.5 shadow-card">
      <dt className="text-xs text-muted-foreground">
        <Subscripted text={label} />
      </dt>
      <dd className="m-0 text-[22px] font-semibold tracking-[-0.02em] tabular-nums">
        {value}
      </dd>
      {detail !== undefined && (
        <dd className="m-0 text-xs text-muted-foreground">
          <Subscripted text={detail} />
        </dd>
      )}
    </div>
  );
}

/** The steps of a fit, numbered and joined by a line, as the design draws them. */
function FitLog({ steps }: { steps: readonly LogStep[] }) {
  return (
    <ol
      aria-label={text.log.title}
      className="m-0 mt-3 flex list-none flex-col p-0"
    >
      {steps.map((step, at) => {
        const last = at === steps.length - 1;
        return (
          <li key={step.title} className="flex gap-3">
            <div className="flex flex-none flex-col items-center">
              <span
                aria-hidden="true"
                className={
                  last
                    ? "flex size-6 items-center justify-center rounded-full bg-primary text-xs font-semibold text-primary-foreground"
                    : "flex size-6 items-center justify-center rounded-full border bg-muted text-xs font-semibold"
                }
              >
                {at + 1}
              </span>
              {!last && <span className="min-h-3 w-px flex-auto bg-border" />}
            </div>
            <div className="min-w-0 pb-4">
              <div className="font-medium">
                <Subscripted text={step.title} />
              </div>
              <div className="text-[13px] text-muted-foreground">
                <Subscripted text={step.text} />
              </div>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

/**
 * Whether an issue is a fit's caution about one measured quantity, such as too few points of R_H,
 * which the result panel shows beside that quantity's RMSE and no derived graph draws.
 */
function measuredOnly(mode: FitModeDescription, id: string): boolean {
  const issue = mode.known_issues.find((known) => known.id === id);
  return issue?.condition === "fit_result" && issue.columns.length > 0;
}

const NOTHING: LiveCalc = { result: null, busy: false, error: null };

/** The design's additional graphs, each in a chart of its own. */
const MORE_GRAPHS: readonly ChartTab[] = [
  "chemical_potential",
  "bands",
  "carrier_concentration",
  "lorenz_number",
  "thermal_conductivity",
  "bipolar_thermal_conductivity",
  "power_factor",
  "hall_mobility",
  "weighted_mobility",
  "pisarenko",
  "jonker",
];

/** The graphs whose x axis is not only temperature, or that pair measured points, saved as drawn. */
function savedAsDrawn(tab: ChartTab): boolean {
  return SWEEP_TABS.includes(tab) || PAIRED_POINT_TABS.includes(tab);
}

/** One additional graph, with what is known to be wrong with its curve. */
function MoreGraph({
  tab,
  mode,
  measured,
  derived,
  sweep,
  onExport,
  onExportDrawn,
}: {
  tab: ChartTab;
  mode: FitModeDescription;
  measured: LiveCalc;
  derived: LiveCalc;
  sweep: LiveCalc<DopingSweepResponse>;
  onExport: Exporter["graph"];
  onExportDrawn: Exporter["drawn"];
}) {
  const data = useSessionStore((state) => state.data);
  const sample = sampleName(data)?.name ?? null;
  const interpolation = useSessionStore((state) => state.interpolation);
  const parameters = useSessionStore((state) => state.parameters);
  const fit = useSessionStore((state) => state.fit);
  const minK = useSessionStore((state) => state.selection.minTemperatureK);
  const maxK = useSessionStore((state) => state.selection.maxTemperatureK);
  const scattering = useSessionStore((state) => state.selection.scattering);
  const sweepTemperatureK = useSessionStore((state) => state.sweepTemperatureK);
  const sweepTab = SWEEP_TABS.includes(tab);
  const bandGapK = bandGapForTab(tab, mode, parameters);
  // Kept between renders, as a new range redraws the chart.
  const fitRange = useMemo(
    () => (minK === null || maxK === null ? null : { minK, maxK }),
    [minK, maxK],
  );
  const { data: models } = useModels();
  const energy = models?.energy_display ?? ENERGY_IN_K;
  const plotRef = useRef<HTMLDivElement>(null);
  const titleId = useId();
  // The total of S of the bands, and the points of σ and of the paired quantities, come with the
  // measured curves.
  const usesMeasured =
    tab === "bands" ||
    tab === "conductivity" ||
    PAIRED_POINT_TABS.includes(tab);
  const total = usesMeasured ? measured.result : null;
  const swept = sweepTab ? sweep.result : null;
  // Kept between renders, as a new view redraws the chart.
  const view = useMemo(
    () =>
      chartTabView(
        tab,
        mode,
        {
          data,
          interpolation,
          bandGapK,
          energy,
          fitRange,
          scattering,
          sweepTemperatureK,
        },
        total,
        derived.result,
        null,
        swept,
      ),
    [
      tab,
      mode,
      data,
      interpolation,
      bandGapK,
      energy,
      fitRange,
      scattering,
      sweepTemperatureK,
      total,
      derived.result,
      swept,
    ],
  );
  // Each flag of the curves it draws: its own kind, and for S by band also the total of S, which
  // comes with the measured curves and their flags of other quantities.
  const drawn = view.empty === null;
  const own = drawn ? (derived.result?.known_issues ?? []) : [];
  // An issue of the fit itself, with no quantity of its own, applies to every curve of its values.
  const fitIssues =
    drawn && fit.status === "done" ? fit.result.known_issues : [];
  const issues = resultIssues(mode, {
    fit: fitIssues,
    measured:
      drawn && tab === "bands" ? (measured.result?.known_issues ?? []) : [],
    derived: own,
  }).filter(
    ({ id, quantities, place }) =>
      !measuredOnly(mode, id) &&
      (own.includes(id) || place === "fit" || quantities.includes("seebeck")),
  );
  const asDrawn = savedAsDrawn(tab);
  // Only what this chart draws from: paired points need the ρ data. Each failure shows, so one
  // hides no other.
  const fromMeasured = asDrawn
    ? drawsMeasuredCurves(tab, mode, data)
    : usesMeasured;
  const failures = [
    ...new Set(
      (sweepTab
        ? [sweep]
        : [derived, ...(fromMeasured ? [measured] : [])]
      ).flatMap(({ error }) => (error === null ? [] : [failureText(error)])),
    ),
  ];
  const busy = sweepTab
    ? sweep.busy
    : derived.busy || (fromMeasured && measured.busy);
  // What it drew, with the API's names: the total of S of the bands comes with the measured curves.
  const answer = drawn ? derived.result : null;
  const totalS = total?.curves.seebeck_v_per_k;
  const exported =
    answer === null
      ? null
      : [
          ...(tab === "bands" && totalS !== undefined
            ? [{ name: "seebeck_v_per_k", values: totalS }]
            : []),
          ...Object.entries(answer.curves).map(([name, values]) => ({
            name,
            values,
          })),
        ];
  return (
    <section
      aria-labelledby={titleId}
      className="flex min-w-0 flex-col gap-2 rounded-lg border p-3"
    >
      <div className="flex items-start justify-between gap-2">
        <h3
          id={titleId}
          className="m-0 flex flex-wrap items-center gap-1.5 text-sm font-medium"
        >
          <Subscripted text={chartText.tabs[tab]} />
          {issues.map(({ id, severity }) => (
            <Badge key={id} variant="outline">
              {fitText.issueMark[severity]}
            </Badge>
          ))}
        </h3>
        {/* Saving the picture and the data, side by side at the end. */}
        <div className="flex flex-none items-center gap-0.5">
          {/* The graphs from Model fit say when they update, as they do there. */}
          {asDrawn && (
            <span
              role="status"
              className="inline-flex size-4 flex-none text-muted-foreground"
            >
              {busy && (
                <>
                  <LoaderCircleIcon
                    aria-hidden="true"
                    className="size-4 animate-spin"
                  />
                  <span className="sr-only">{chartText.updating}</span>
                </>
              )}
            </span>
          )}
          {sweepTab && (
            <SweepTemperatureField
              key={sweepTemperatureK}
              temperatureK={sweepTemperatureK}
            />
          )}
          {view.empty === null && (
            <SaveImageButton
              plotRef={plotRef}
              name={chartText.tabs[tab]}
              sample={sample}
            />
          )}
          <Tooltip>
            <TooltipTrigger asChild>
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label={plainSubscripts(
                  exportText.graph(chartText.tabs[tab]),
                )}
                disabled={
                  asDrawn
                    ? !drawn || !hasNumbers(view)
                    : answer === null || exported === null
                }
                onClick={() => {
                  // As drawn: against the chart's own x axis, with its measured points.
                  if (asDrawn) {
                    const xAxisTitle =
                      view.xAxis?.title ?? chartText.temperatureAxis;
                    const source = sweepTab ? sweep.result : derived.result;
                    void onExportDrawn(
                      chartFileName(chartText.tabs[tab], "csv"),
                      (header) => chartCsv(view, xAxisTitle, header),
                      issues.map(({ id }) => id),
                      source?.core_version,
                    );
                  } else if (answer !== null && exported !== null) {
                    void onExport(
                      tab,
                      answer.temperature_k,
                      exported,
                      issues.map(({ id }) => id),
                      answer.core_version,
                    );
                  }
                }}
              >
                <DownloadIcon aria-hidden="true" />
              </Button>
            </TooltipTrigger>
            <TooltipContent>{exportText.saveAsData}</TooltipContent>
          </Tooltip>
        </div>
      </div>
      {failures.map((failure) => (
        <p key={failure} role="alert" className="m-0 text-xs text-destructive">
          <Subscripted text={failure} />
        </p>
      ))}
      <TransportChart
        plotRef={plotRef}
        empty={view.empty}
        curves={view.curves}
        measurements={view.measurements}
        interpolated={view.interpolated}
        referenceLines={view.referenceLines}
        // Its model curve runs beyond the fit range, so the chart shows where that is.
        fitRange={view.xAxis === undefined ? fitRange : null}
        xAxisTitle={view.xAxis?.title ?? chartText.temperatureAxis}
        xAxisScale={view.xAxis?.scale ?? true}
        xAxisSpan={view.xAxis?.span ?? null}
        xAxisLog={view.xAxis?.log ?? false}
        yAxisTitle={view.yAxisTitle}
        yLimit={view.yLimit ?? null}
        yAxisLog={view.yAxisLog}
        description={view.description}
        failedText={chartText.failed}
        beyondFitRange={beyondFitRange(fitRange)}
      />
      {view.note !== null && (
        <p className="m-0 text-xs text-muted-foreground">
          <Subscripted text={view.note} />
        </p>
      )}
      {issues.map(({ id, severity, text: issue }) => (
        <p key={id} className="m-0 text-xs text-muted-foreground">
          <Subscripted
            text={text.issue(fitText.issueSeverity[severity], issue)}
          />
        </p>
      ))}
    </section>
  );
}

/** Where the page stands before there is a fit to sum up. */
function NoResult({ message }: { message: string }) {
  return (
    <div className="flex flex-col items-start gap-3 rounded-xl border bg-card p-5 shadow-card">
      <p className="m-0 text-muted-foreground">
        <Subscripted text={message} />
      </p>
      <Button variant="outline" asChild>
        <Link to="/fit">{text.toFit}</Link>
      </Button>
    </div>
  );
}

/** The last fit: what was fitted, how well, and what is known to be wrong with it. */
export function ResultsPage() {
  const { data: models, isPending, isError } = useModels();
  const selection = useSessionStore((state) => state.selection);
  const parameters = useSessionStore((state) => state.parameters);
  const data = useSessionStore((state) => state.data);
  const fit = useSessionStore((state) => state.fit);
  const customBounds = useSessionStore((state) => state.customBounds);
  const held = useSessionStore((state) => state.held);
  const interpolation = useSessionStore((state) => state.interpolation);
  const runs = useSessionStore((state) => state.runs);
  const numericalStart = useSessionStore((state) => state.fitStartNumerical);
  const startNet = useSessionStore((state) => state.fitStartNet);

  const model = models?.models.find(({ id }) => id === selection.model);
  const mode = fitModeOf(model, selection.fitMode);
  const summed =
    model !== undefined && mode !== undefined && hasFittedValues(fit);
  const { measured, derived, sweep } = useResultCurves(summed);
  const graphsId = useId();
  const exporter = useExport();
  const report = useReport({ mode, measured, derived });
  const reportStatusId = useId();
  const badge = fitBadge(fit, mode?.iterative === true);
  const title = <title>{`${text.pageTitle} · ${STRINGS.appName}`}</title>;

  if (!summed || model === undefined || mode === undefined) {
    // A change of values on the fit screen ends its result, so "no fit" is about these values.
    const message = isPending
      ? modelText.loading
      : isError
        ? modelText.loadFailed
        : fit.status === "idle"
          ? text.noFit
          : fit.status === "waiting" || fit.status === "running"
            ? text.running
            : text.noValues;
    return (
      <div className="flex flex-col gap-4">
        {title}
        <PageHeading
          title={text.title}
          {...(badge === null ? {} : { status: <StatusBadge {...badge} /> })}
        />
        <NoResult message={message} />
        {/* Earlier fits stay to compare when the values now in use have none. */}
        <RunComparison />
      </div>
    );
  }

  const demo = QUANTITIES.flatMap((quantity) => {
    const source = data[quantity]?.source;
    return source?.kind === "demo" ? [source.messageKey] : [];
  });
  const {
    minTemperatureK: minK,
    maxTemperatureK: maxK,
    scattering,
  } = selection;
  const subtitle = text.summary(
    [
      demo.length > 0 ? dataText.demoSource : null,
      modelLabel(model.id),
      scattering === null ? null : scatteringName(scattering),
      text.modeLabel(
        mode.quantities.map((quantity) => dataText.quantities[quantity].symbol),
      ),
      minK === null || maxK === null
        ? null
        : fitText.rangeSummary(formatNumber(minK), formatNumber(maxK)),
      ...limitedRanges(interpolation, mode.quantities).map(
        ({ quantity, minK: low, maxK: high }) =>
          fitText.limitedRangeSummary(
            dataText.quantities[quantity].symbol,
            formatNumber(low),
            formatNumber(high),
          ),
      ),
      ...unitSummary(data, mode),
    ].filter((part) => part !== null),
  );

  const rows = resultRows(
    model,
    mode,
    selection,
    parameters[mode.id],
    fit,
    customBounds[mode.id],
    held[mode.id],
  );
  const issues = resultIssues(mode, {
    fit: fit.status === "done" ? fit.result.known_issues : [],
    measured: measured.result?.known_issues ?? [],
    derived: [],
  });
  const iterations = fitIterations(fit);
  const engine = engineReport(fit);
  const interpolated = fitInterpolated(fit, runs, interpolation.enabled);
  const chi2 = fitChi2(fit, interpolated);
  const spread = uncertainties(fit, mode, scattering);
  const endNote = fitEndNote(fit, mode.max_iterations ?? null);
  // Keyed by where each comes from, as two unknown issues can read the same.
  const notes = [
    ...[...new Set(demo)].map((key) => ({
      key: `demo:${key}`,
      text: noticeText(key),
    })),
    ...(endNote === null ? [] : [{ key: "end", text: endNote }]),
    // Its known issues come with the curves, so without them some may be missing.
    ...(measured.error === null
      ? []
      : [{ key: "rmse", text: fitText.rmseFailed }]),
    ...issues.map(({ id, severity, text: issue }) => ({
      key: `issue:${id}`,
      text: text.issue(fitText.issueSeverity[severity], issue),
    })),
    ...(rows.some(({ atBound }) => atBound)
      ? [{ key: "bound", text: fitText.atBoundNote }]
      : []),
  ];

  return (
    <div className="flex flex-col gap-4">
      {title}
      <ReportHeader
        apiVersion={report.apiVersion}
        serverCoreVersion={report.serverCoreVersion}
        curveCoreVersions={report.curveCoreVersions}
        mode={mode}
        curve={measured.result}
      />
      <PageHeading
        title={text.title}
        subtitle={subtitle}
        {...(badge === null ? {} : { status: <StatusBadge {...badge} /> })}
        actions={
          <>
            <ClearResults />
            <ExportButtons exporter={exporter} />
            <Button
              disabled={report.preparing || !report.ready}
              aria-describedby={reportStatusId}
              onClick={() => void report.prepare()}
            >
              <PrinterIcon aria-hidden="true" />
              {report.preparing ? reportText.preparing : reportText.button}
            </Button>
          </>
        }
      />
      {/* Why the button waits, and that it works, said on screen and to a screen reader. */}
      <p
        id={reportStatusId}
        role="status"
        className="m-0 text-xs text-muted-foreground empty:hidden print:hidden"
      >
        {report.preparing
          ? reportText.preparingStatus
          : report.ready
            ? ""
            : reportText.waiting}
      </p>
      {report.failed && (
        <p role="alert" className="m-0 text-xs text-destructive print:hidden">
          {reportText.failed}
        </p>
      )}
      {exporter.failed && (
        <p role="alert" className="m-0 text-xs text-destructive print:hidden">
          {exportText.failed}
        </p>
      )}
      <dl className="m-0 flex flex-wrap gap-3">
        <Kpi
          label={text.model}
          value={modelLabel(model.id)}
          detail={model.name}
        />
        {scattering !== null && (
          <Kpi label={text.scattering} value={scatteringName(scattering)} />
        )}
        {mode.quantities.map((quantity) => {
          const rmse = measured.result?.rmse?.[quantity];
          // Missing data, a failed or pending calculation each say so, and none passes for another.
          const detail =
            measured.stale === true
              ? fitText.rmseOutdated
              : (rmseIssueText(measured.result, quantity) ??
                (rmse !== undefined
                  ? text.inRange
                  : data[quantity] === undefined
                    ? text.noRmse
                    : measured.error !== null
                      ? text.rmseFailed
                      : text.rmseCalculating));
          return (
            <Kpi
              key={quantity}
              label={text.rmse(rmseSymbol(quantity, data))}
              value={rmse === undefined ? text.noValue : rmseText(rmse)}
              detail={detail}
            />
          );
        })}
        {mode.iterative && countsIterations(fit, selection) && (
          <Kpi
            label={text.iterations}
            value={iterations ?? fitText.noIterations}
            detail={
              mode.max_iterations === null || mode.max_iterations === undefined
                ? ""
                : fitText.iterationLimit(mode.max_iterations)
            }
          />
        )}
        {chi2 !== null && (
          <Kpi
            label={text.engine.reducedChi2}
            value={chi2.value}
            detail={chi2.detail}
          />
        )}
      </dl>
      <div className="flex flex-wrap items-stretch gap-4">
        <div className="min-w-0 flex-[999_1_520px]">
          <Panel
            title={text.parametersTitle}
            subtitle={text.parametersSubtitle}
          >
            <div className="mt-3">
              <Table aria-label={text.parameterTable}>
                <TableHeader>
                  <TableRow>
                    <TableHead>{text.columns.parameter}</TableHead>
                    <TableHead>{text.columns.meaning}</TableHead>
                    <TableHead className="text-right">
                      {text.columns.value}
                    </TableHead>
                    {engine !== null && (
                      <TableHead className="text-right">
                        {/* What ± means, and what it takes as fixed, kept to a hover so the table stays short. */}
                        <span className="inline-flex items-center gap-1">
                          {text.engine.uncertaintyColumn}
                          <Tooltip>
                            <TooltipTrigger asChild>
                              <button
                                type="button"
                                className="inline-flex text-muted-foreground"
                                aria-label={text.engine.uncertaintyAbout}
                              >
                                <InfoIcon
                                  className="size-3.5"
                                  aria-hidden="true"
                                />
                              </button>
                            </TooltipTrigger>
                            <TooltipContent className="max-w-80 text-left">
                              <Subscripted
                                text={[
                                  text.engineUncertaintyNote,
                                  twoStepNote(
                                    engine,
                                    rows,
                                    bandCount(selection),
                                    scattering,
                                    fit.status === "done"
                                      ? (fit.result.held ?? [])
                                      : [],
                                  ),
                                ]
                                  .filter((note) => note !== null)
                                  .join(" ")}
                              />
                            </TooltipContent>
                          </Tooltip>
                        </span>
                      </TableHead>
                    )}
                    <TableHead className="text-right">
                      {text.columns.bounds}
                    </TableHead>
                    <TableHead className="text-right">
                      {text.columns.status}
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((row) => (
                    <TableRow key={row.name}>
                      <TableCell className="font-medium">
                        <span className="inline-flex flex-wrap items-center gap-1.5">
                          <Subscripted text={row.symbol} />
                        </span>
                      </TableCell>
                      <TableCell className="whitespace-normal text-muted-foreground">
                        <Subscripted text={row.meaning} />
                      </TableCell>
                      <TableCell className="text-right font-mono">
                        {row.value === "" ? text.noValue : row.value}
                      </TableCell>
                      {engine !== null && (
                        <TableCell className="text-right font-mono">
                          {spread.get(row.name)?.text ?? text.noValue}
                          {spread.get(row.name)?.varies === true && (
                            <>
                              <br />
                              <Badge variant="warning">
                                {text.engine.differs}
                              </Badge>
                            </>
                          )}
                        </TableCell>
                      )}
                      <TableCell className="text-right font-mono text-muted-foreground">
                        {row.bounds === "" ? text.noValue : row.bounds}
                      </TableCell>
                      <TableCell className="text-right">
                        <ParameterStatusBadge status={row.status} />
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
            {/* Beside the statuses it qualifies, rather than after the graphs. */}
            {hasFittedValues(fit) &&
              (engine === null || engine.multistart_incomplete === true) && (
                <p className="m-0 mt-3 text-xs text-muted-foreground">
                  {engine === null
                    ? text.uncertaintyNote
                    : text.engineIncompleteNote}
                </p>
              )}
            <TemperatureInformation fit={fit} />
          </Panel>
        </div>
        {/* The report leaves the log out. */}
        <div className="min-w-0 flex-[1_1_320px] print:hidden">
          <Panel title={text.log.title} subtitle={text.log.subtitle}>
            <FitLog
              steps={fitLog(
                mode,
                scattering,
                fit,
                startNet,
                numericalStart,
                // Explicit DPB holds m₁ for itself in a fit without R_H, so no step finds it.
                heldForFit(selection, held[mode.id] ?? []),
              )}
            />
          </Panel>
        </div>
      </div>
      <OtherSolutions
        fit={fit}
        mode={mode}
        scattering={scattering}
        interpolated={interpolated}
      />
      {/* On paper, pictures of fixed size take the place of live charts, which do not resize. */}
      <ReportCharts charts={report.charts} />
      <RunComparison />
      <section
        aria-labelledby={graphsId}
        className="rounded-xl border bg-card p-5 shadow-card print:hidden"
      >
        <h2
          id={graphsId}
          className="m-0 text-base font-semibold tracking-[-0.01em]"
        >
          {text.graphs.title}
        </h2>
        <p className="mt-1 mb-0 text-[13px] text-muted-foreground">
          <Subscripted text={text.graphs.subtitle} />
        </p>
        <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          {MORE_GRAPHS.map((tab) => {
            const kind = derivedKind(tab, mode);
            return (
              <MoreGraph
                key={tab}
                tab={tab}
                mode={mode}
                onExport={exporter.graph}
                onExportDrawn={exporter.drawn}
                measured={measured}
                derived={kind === null ? NOTHING : derived[kind]}
                sweep={sweep}
              />
            );
          })}
        </div>
      </section>
      {notes.length > 0 && (
        <section
          aria-label={text.notes}
          className="flex gap-2.5 rounded-xl border bg-muted/40 px-4 py-3.5 text-[13px]"
        >
          <InfoIcon className="mt-0.5 size-4 flex-none" aria-hidden="true" />
          <div className="flex flex-col gap-1">
            {notes.map((note) => (
              <p key={note.key} className="m-0">
                <Subscripted text={note.text} />
              </p>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

/** How many bands the selection has, for how a two-step fit weighed them. */
function bandCount(selection: Selection): number {
  if (selection.model === "spb" || selection.model === "skb") return 1;
  return isComposition(selection) ? compositionBands(selection).length : 2;
}
