import { InfoIcon, PrinterIcon } from "lucide-react";
import { type ReactNode, useId } from "react";
import { Link } from "react-router";

import { fitModeOf, heldForFit } from "@entities/fit-model";
import {
  derivedKind,
  engineReport,
  fitBadge,
  fitChi2,
  fitEndNote,
  fitInterpolated,
  fitIterations,
  fitLog,
  type FitState,
  hasFittedValues,
  type LiveCalc,
  NotDescribedBadge,
  resultIssues,
  resultRows,
  SESSION_STRINGS,
  uncertainties,
  useModels,
  useResultCurves,
} from "@entities/session";
import { ClearResults } from "@features/clear-results";
import { ExportButtons, useExport } from "@features/export";
import type { Schema } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { Subscripted } from "@shared/lib/subscripts";
import { Button } from "@shared/ui/button";
import { PageHeading, Panel } from "@shared/ui/layout";
import { StatusBadge } from "@shared/ui/status-badge";

import { RESULTS_STRINGS } from "../config/strings";
import { MORE_GRAPHS, NOTHING } from "../lib/more-graph";
import {
  demoKeys,
  noResultMessage,
  resultNotes,
  resultSubtitle,
} from "../lib/result-summary";
import { useResultSession } from "../model/use-result-session";
import { FitLog } from "./fit-log";
import { MoreGraph } from "./more-graph";
import { OtherSolutions } from "./other-solutions";
import { ReportCharts, ReportHeader, useReport } from "./report";
import { ResultKpis } from "./result-kpis";
import { ResultParameters } from "./result-parameters";
import { RunComparison } from "./run-comparison";

const { results: text, export: exportText } = SESSION_STRINGS;
const { report: reportText } = RESULTS_STRINGS;

type Exporter = ReturnType<typeof useExport>;
type Report = ReturnType<typeof useReport>;
type Session = ReturnType<typeof useResultSession>;
type Curves = ReturnType<typeof useResultCurves>;
type Badge = ReturnType<typeof fitBadge>;

const statusOf = (badge: Badge, fit: FitState) =>
  badge === null
    ? {}
    : {
        status: (
          <>
            <StatusBadge {...badge} />
            <NotDescribedBadge fit={fit} />
          </>
        ),
      };

const NoResult = ({ message }: { message: string }) => (
  <div className="flex flex-col items-start gap-3 rounded-xl border bg-card p-5 shadow-card">
    <p className="m-0 text-muted-foreground">
      <Subscripted text={message} />
    </p>
    <Button variant="outline" asChild>
      <Link to="/fit">{text.toFit}</Link>
    </Button>
  </div>
);

const reportStatusText = (report: Report): string => {
  if (report.preparing) {
    return reportText.preparingStatus;
  }

  return report.ready ? "" : reportText.waiting;
};

const ReportButton = ({
  report,
  statusId,
}: {
  report: Report;
  statusId: string;
}) => (
  <Button
    disabled={report.preparing || !report.ready}
    aria-describedby={statusId}
    onClick={() => void report.prepare()}
  >
    <PrinterIcon aria-hidden="true" />
    {report.preparing ? reportText.preparing : reportText.button}
  </Button>
);

const ReportStatus = ({
  report,
  statusId,
  exportFailed,
}: {
  report: Report;
  statusId: string;
  exportFailed: boolean;
}) => (
  <>
    {/* Why the button waits, and that it works, said on screen and to a screen reader. */}
    <p
      id={statusId}
      role="status"
      className="m-0 text-xs text-muted-foreground empty:hidden print:hidden"
    >
      {reportStatusText(report)}
    </p>
    {report.failed && (
      <p role="alert" className="m-0 text-xs text-destructive print:hidden">
        {reportText.failed}
      </p>
    )}
    {exportFailed && (
      <p role="alert" className="m-0 text-xs text-destructive print:hidden">
        {exportText.failed}
      </p>
    )}
  </>
);

const MoreGraphs = ({
  id,
  mode,
  curves,
  exporter,
}: {
  id: string;
  mode: Schema<"FitModeResponse">;
  curves: Curves;
  exporter: Exporter;
}) => (
  <section
    aria-labelledby={id}
    className="rounded-xl border bg-card p-5 shadow-card print:hidden"
  >
    <h2 id={id} className="m-0 text-base font-semibold tracking-[-0.01em]">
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
            measured={curves.measured}
            derived={kind === null ? NOTHING : curves.derived[kind]}
            sweep={curves.sweep}
          />
        );
      })}
    </div>
  </section>
);

const ResultNotes = ({
  notes,
}: {
  notes: readonly { key: string; text: string }[];
}) =>
  notes.length === 0 ? null : (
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
  );

interface ResultProps {
  title: ReactNode;
  badge: Badge;
  model: Schema<"ModelResponse">;
  mode: Schema<"FitModeResponse">;
  session: Session;
  curves: Curves;
  graphsId: string;
  exporter: Exporter;
  report: Report;
  reportStatusId: string;
}

const LogPanel = ({
  mode,
  session,
}: {
  mode: Schema<"FitModeResponse">;
  session: Session;
}) => (
  <Panel title={text.log.title} subtitle={text.log.subtitle}>
    <FitLog
      steps={fitLog({
        mode,
        scattering: session.selection.scattering,
        fit: session.fit,
        startNet: session.startNet,
        numerical: session.numericalStart,
        // Explicit DPB holds m₁ for itself in a fit without R_H, so no step finds it.
        held: heldForFit(session.selection, session.held[mode.id] ?? []),
      })}
    />
  </Panel>
);

const resultFacts = (
  { model, mode, session }: ResultProps,
  measured: LiveCalc,
) => {
  const { selection, fit } = session;
  const demo = demoKeys(session.data);
  const rows = resultRows({
    model,
    mode,
    selection,
    saved: session.parameters[mode.id],
    fit,
    custom: session.customBounds[mode.id],
    held: session.held[mode.id],
  });
  const issues = resultIssues(mode, {
    fit: fit.status === "done" ? fit.result.known_issues : [],
    measured: measured.result?.known_issues ?? [],
    derived: [],
  });
  const endNote = fitEndNote(fit, mode);
  const subtitle = resultSubtitle({
    demo: demo.length > 0,
    modelId: model.id,
    mode,
    selection,
    interpolation: session.interpolation,
    data: session.data,
  });

  return {
    subtitle,
    rows,
    notes: resultNotes({ demo, endNote, measured, issues, rows }),
  };
};

const ResultHeading = ({
  props: { mode, session, curves, report, exporter, badge, reportStatusId },
  subtitle,
}: {
  props: ResultProps;
  subtitle: string;
}) => (
  <>
    <ReportHeader
      apiVersion={report.apiVersion}
      serverCoreVersion={report.serverCoreVersion}
      curveCoreVersions={report.curveCoreVersions}
      mode={mode}
      curve={curves.measured.result}
    />
    <PageHeading
      title={text.title}
      subtitle={subtitle}
      {...statusOf(badge, session.fit)}
      actions={
        <>
          <ClearResults />
          <ExportButtons exporter={exporter} />
          <ReportButton report={report} statusId={reportStatusId} />
        </>
      }
    />
  </>
);

const Result = (props: ResultProps) => {
  const { model, mode, session, curves, report, exporter } = props;
  const { selection, fit } = session;
  const { measured } = curves;
  const { subtitle, rows, notes } = resultFacts(props, measured);
  const interpolated = fitInterpolated(
    fit,
    session.runs,
    session.interpolation.enabled,
  );

  return (
    <div className="flex flex-col gap-4">
      {props.title}
      <ResultHeading props={props} subtitle={subtitle} />
      <ReportStatus
        report={report}
        statusId={props.reportStatusId}
        exportFailed={exporter.failed}
      />
      <ResultKpis
        model={model}
        mode={mode}
        selection={selection}
        fit={fit}
        data={session.data}
        measured={measured}
        iterations={fitIterations(fit)}
        chi2={fitChi2(fit, interpolated)}
      />
      <div className="flex flex-wrap items-stretch gap-4">
        <div className="min-w-0 flex-[999_1_520px]">
          <ResultParameters
            engine={engineReport(fit)}
            rows={rows}
            spread={uncertainties(fit, mode, selection.scattering)}
            selection={selection}
            fit={fit}
          />
        </div>
        {/* The report leaves the log out. */}
        <div className="min-w-0 flex-[1_1_320px] print:hidden">
          <LogPanel mode={mode} session={session} />
        </div>
      </div>
      <OtherSolutions
        fit={fit}
        mode={mode}
        scattering={selection.scattering}
        interpolated={interpolated}
      />
      {/* On paper, pictures of fixed size take the place of live charts, which do not resize. */}
      <ReportCharts charts={report.charts} />
      <RunComparison />
      <MoreGraphs
        id={props.graphsId}
        mode={mode}
        curves={curves}
        exporter={exporter}
      />
      <ResultNotes notes={notes} />
    </div>
  );
};

export const ResultsPage = () => {
  const { data: models, isPending, isError } = useModels();
  const session = useResultSession();
  const { selection, fit } = session;

  const model = models?.models.find(({ id }) => id === selection.model);
  const mode = fitModeOf(model, selection.fitMode);
  const summed =
    model !== undefined && mode !== undefined && hasFittedValues(fit);
  const curves = useResultCurves(summed);
  const { measured, derived } = curves;
  const graphsId = useId();
  const exporter = useExport();
  const report = useReport({ mode, measured, derived });
  const reportStatusId = useId();
  const badge = fitBadge(fit, mode?.iterative === true);
  const title = (
    <title>{`${text.pageTitle} · ${SHARED_STRINGS.appName}`}</title>
  );

  if (!summed || model === undefined || mode === undefined) {
    return (
      <div className="flex flex-col gap-4">
        {title}
        <PageHeading title={text.title} {...statusOf(badge, fit)} />
        <NoResult message={noResultMessage({ isPending, isError, fit })} />
        {/* Earlier fits stay to compare when the values now in use have none. */}
        <RunComparison />
      </div>
    );
  }

  return (
    <Result
      title={title}
      badge={badge}
      model={model}
      mode={mode}
      session={session}
      curves={curves}
      graphsId={graphsId}
      exporter={exporter}
      report={report}
      reportStatusId={reportStatusId}
    />
  );
};
