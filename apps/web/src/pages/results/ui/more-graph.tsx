import { DownloadIcon, LoaderCircleIcon } from "lucide-react";
import type { RefObject } from "react";

import {
  type ChartTab,
  type chartTabView,
  type LiveCalc,
  type resultIssues,
  SESSION_STRINGS,
  SWEEP_TABS,
} from "@entities/session";
import type { useExport } from "@features/export";
import { chartCsv, hasNumbers } from "@features/export";
import type { Schema } from "@shared/api";
import { plainSubscripts, Subscripted } from "@shared/lib/subscripts";
import { Badge } from "@shared/ui/badge";
import { Button } from "@shared/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@shared/ui/tooltip";
import {
  chartFileName,
  SaveImageButton,
  TransportChart,
} from "@shared/ui/transport-chart";
import { beyondFitRange, SweepTemperatureField } from "@widgets/chart-grid";

import {
  exportedCurves,
  graphBehind,
  graphBusy,
  graphFailures,
  graphIssues,
  graphOutdated,
  savedAsDrawn,
  xAxisProps,
} from "../lib/more-graph";
import { useMoreGraph } from "../model/use-more-graph";

const {
  results: text,
  fit: fitText,
  chart: chartText,
  export: exportText,
} = SESSION_STRINGS;

type Exporter = ReturnType<typeof useExport>;
type View = ReturnType<typeof chartTabView>;
type Issues = ReturnType<typeof resultIssues>;
type FitRange = { minK: number; maxK: number } | null;

const GraphTitle = ({
  id,
  tab,
  issues,
}: {
  id: string;
  tab: ChartTab;
  issues: Issues;
}) => (
  <h3
    id={id}
    className="m-0 flex flex-wrap items-center gap-1.5 text-sm font-medium"
  >
    <Subscripted text={chartText.tabs[tab]} />
    {issues.map(({ id: issue, severity }) => (
      <Badge key={issue} variant="outline">
        {fitText.issueMark[severity]}
      </Badge>
    ))}
  </h3>
);

const UpdatingStatus = ({ busy }: { busy: boolean }) => (
  <span
    role="status"
    className="inline-flex size-4 flex-none text-muted-foreground"
  >
    {busy && (
      <>
        <LoaderCircleIcon aria-hidden="true" className="size-4 animate-spin" />
        <span className="sr-only">{chartText.updating}</span>
      </>
    )}
  </span>
);

const ExportGraphButton = ({
  tab,
  disabled,
  onClick,
}: {
  tab: ChartTab;
  disabled: boolean;
  onClick: () => void;
}) => (
  <Tooltip>
    <TooltipTrigger asChild>
      <Button
        variant="ghost"
        size="icon-sm"
        aria-label={plainSubscripts(exportText.graph(chartText.tabs[tab]))}
        disabled={disabled}
        onClick={onClick}
      >
        <DownloadIcon aria-hidden="true" />
      </Button>
    </TooltipTrigger>
    <TooltipContent>{exportText.saveAsData}</TooltipContent>
  </Tooltip>
);

const GraphChart = ({
  plotRef,
  view,
  outdated,
  fitRange,
}: {
  plotRef: RefObject<HTMLDivElement | null>;
  view: View;
  outdated: boolean;
  fitRange: FitRange;
}) => (
  <TransportChart
    plotRef={plotRef}
    empty={view.empty}
    curves={view.curves}
    outdated={outdated}
    measurements={view.measurements}
    interpolated={view.interpolated}
    referenceLines={view.referenceLines}
    {...xAxisProps(view, fitRange)}
    yAxisTitle={view.yAxisTitle}
    yLimit={view.yLimit ?? null}
    yAxisLog={view.yAxisLog}
    description={view.description}
    failedText={chartText.failed}
    beyondFitRange={beyondFitRange(fitRange)}
  />
);

const GraphNotes = ({
  note,
  issues,
}: {
  note: string | null;
  issues: Issues;
}) => (
  <>
    {note !== null && (
      <p className="m-0 text-xs text-muted-foreground">
        <Subscripted text={note} />
      </p>
    )}
    {issues.map(({ id, severity, text: issue }) => (
      <p key={id} className="m-0 text-xs text-muted-foreground">
        <Subscripted
          text={text.issue(fitText.issueSeverity[severity], issue)}
        />
      </p>
    ))}
  </>
);

interface GraphProps {
  tab: ChartTab;
  mode: Schema<"FitModeResponse">;
  measured: LiveCalc;
  derived: LiveCalc;
  sweep: LiveCalc<Schema<"DopingSweepResponse">>;
  onExport: Exporter["graph"];
  onExportDrawn: Exporter["drawn"];
}

/** Saves the chart as drawn, or its curves as calculated, with the issues it shows. */
const graphExport = ({
  props,
  view,
  issues,
  total,
}: {
  props: GraphProps;
  view: View;
  issues: Issues;
  total: Schema<"CalcResponse"> | null;
}) => {
  const { tab, derived, sweep, onExport, onExportDrawn } = props;
  const asDrawn = savedAsDrawn(tab);
  const drawn = view.empty === null;
  const answer = drawn ? derived.result : null;
  const exported = exportedCurves({ tab, answer, total });
  const ids = issues.map(({ id }) => id);
  const save = () => {
    if (asDrawn) {
      const xAxisTitle = view.xAxis?.title ?? chartText.temperatureAxis;
      const source = SWEEP_TABS.includes(tab) ? sweep.result : derived.result;
      void onExportDrawn(
        chartFileName(chartText.tabs[tab], "csv"),
        (header) => chartCsv(view, xAxisTitle, header),
        ids,
        source?.core_version,
      );
    } else if (answer !== null && exported !== null) {
      void onExport({
        name: tab,
        temperatureK: answer.temperature_k,
        curves: exported,
        issues: ids,
        coreVersion: answer.core_version,
      });
    }
  };
  const disabled = asDrawn
    ? !drawn || !hasNumbers(view)
    : answer === null || exported === null;

  return { save, disabled };
};

export const MoreGraph = (props: GraphProps) => {
  const { tab, mode, measured, derived, sweep } = props;
  const graph = useMoreGraph({ tab, mode, measured, derived, sweep });
  const { view, sweepTab, sweepTemperatureK } = graph;
  const issues = graphIssues({
    tab,
    mode,
    view,
    fit: graph.fit,
    measured,
    derived,
  });
  const sources = { tab, mode, data: graph.data, measured, derived, sweep };
  const failures = graphFailures(sources);
  const behind = graphBehind(sources);
  const exporting = graphExport({ props, view, issues, total: graph.total });

  return (
    <section
      aria-labelledby={graph.titleId}
      className="flex min-w-0 flex-col gap-2 rounded-lg border p-3"
    >
      <div className="flex items-start justify-between gap-2">
        <GraphTitle id={graph.titleId} tab={tab} issues={issues} />
        <div className="flex flex-none items-center gap-0.5">
          {/* The graphs from Model fit say when they update, as they do there. */}
          {savedAsDrawn(tab) && <UpdatingStatus busy={graphBusy(sources)} />}
          {sweepTab && (
            <SweepTemperatureField
              key={sweepTemperatureK}
              temperatureK={sweepTemperatureK}
            />
          )}
          {view.empty === null && (
            <SaveImageButton
              plotRef={graph.plotRef}
              name={chartText.tabs[tab]}
              sample={graph.sample}
              disabled={behind}
            />
          )}
          <ExportGraphButton
            tab={tab}
            disabled={exporting.disabled || behind}
            onClick={exporting.save}
          />
        </div>
      </div>
      {failures.map((failure) => (
        <p key={failure} role="alert" className="m-0 text-xs text-destructive">
          <Subscripted text={failure} />
        </p>
      ))}
      <GraphChart
        plotRef={graph.plotRef}
        view={view}
        outdated={graphOutdated(sources)}
        fitRange={graph.fitRange}
      />
      <GraphNotes note={view.note} issues={issues} />
    </section>
  );
};
