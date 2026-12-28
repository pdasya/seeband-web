import { AlertCircleIcon } from "lucide-react";
import { memo, useId, useMemo, useRef } from "react";

import { fitModeOf } from "@entities/fit-model";
import { sampleName } from "@entities/measurement";
import {
  derivedKind,
  ENERGY_IN_K,
  type LiveCalc,
  type LiveCurves,
  SESSION_STRINGS,
  SWEEP_TABS,
  useModels,
  useProvidedLiveCurves,
  useSessionStore,
} from "@entities/session";
import { useChartMotion, useGlidingCurves } from "@features/glide";
import { formatNumber } from "@shared/lib/numbers";
import { Subscripted } from "@shared/lib/subscripts";
import { Alert, AlertDescription } from "@shared/ui/alert";
import { type ChartFitRange, TransportChart } from "@shared/ui/transport-chart";

import { panelStatus } from "../lib/panel-status";
import { useChartView } from "../model/use-chart-view";
import { ChartPanelHead } from "./chart-panel-head";

export { failureText } from "../lib/failure-text";

const { chart: text } = SESSION_STRINGS;

const NOTHING: LiveCalc = { result: null, busy: false, error: null };

export const beyondFitRange = (
  fitRange: ChartFitRange | null,
): { label: string; description: string } | undefined =>
  fitRange === null
    ? undefined
    : {
        label: text.beyondFitRange.label,
        description: text.beyondFitRange.description(
          formatNumber(fitRange.minK),
          formatNumber(fitRange.maxK),
        ),
      };

/** A chart over temperature shows the fit range; one with its own axis does not. */
const xAxisProps = (
  axis: ReturnType<typeof useChartView>["xAxis"],
  fitRange: ChartFitRange | null,
) =>
  axis === undefined
    ? {
        fitRange,
        xAxisTitle: text.temperatureAxis,
        xAxisScale: true,
        xAxisSpan: null,
        xAxisLog: false,
      }
    : {
        fitRange: null,
        xAxisTitle: axis.title,
        xAxisScale: axis.scale,
        xAxisSpan: axis.span,
        xAxisLog: axis.log ?? false,
      };

const Failures = ({ failures }: { failures: readonly string[] }) =>
  failures.map((failure) => (
    <Alert key={failure} variant="destructive">
      <AlertCircleIcon aria-hidden="true" />
      <AlertDescription>
        <Subscripted text={failure} />
      </AlertDescription>
    </Alert>
  ));

const ChartNote = ({ note }: { note: string | null }) =>
  note !== null && (
    <p className="m-0 text-xs text-muted-foreground">
      <Subscripted text={note} />
    </p>
  );

const useFitRange = ({
  minTemperatureK: minK,
  maxTemperatureK: maxK,
}: {
  minTemperatureK: number | null;
  maxTemperatureK: number | null;
}) => {
  const fitRange = useMemo(
    (): ChartFitRange | null =>
      minK === null || maxK === null ? null : { minK, maxK },
    [minK, maxK],
  );

  return {
    fitRange,
    beyond: useMemo(() => beyondFitRange(fitRange), [fitRange]),
  };
};

interface ChartPanelProps {
  index: number;
  live: LiveCurves;
}

const ChartPanelView = ({ index, live }: ChartPanelProps) => {
  const labelId = useId();
  const { data: models } = useModels();
  const energy = models?.energy_display ?? ENERGY_IN_K;
  const tab = useSessionStore((state) => state.chartPanels[index] ?? "seebeck");
  const plotRef = useRef<HTMLDivElement>(null);
  const data = useSessionStore((state) => state.data);
  const sample = sampleName(data)?.name ?? null;
  const interpolation = useSessionStore((state) => state.interpolation);
  const parameters = useSessionStore((state) => state.parameters);
  const selection = useSessionStore((state) => state.selection);
  const sweepTemperatureK = useSessionStore((state) => state.sweepTemperatureK);
  const sweepTab = SWEEP_TABS.includes(tab);

  const mode = fitModeOf(
    models?.models.find(({ id }) => id === selection.model),
    selection.fitMode,
  );
  const kind = derivedKind(tab, mode);
  const derived = kind === null ? NOTHING : live.derived[kind];
  const view = useChartView({
    tab,
    mode,
    energy,
    state: { data, interpolation, parameters, selection, sweepTemperatureK },
    live,
    derived,
    sweepTab,
  });
  const { fitRange, beyond } = useFitRange(selection);
  const fitting = useSessionStore((state) => state.fit.status === "running");
  const { failures, busy, behind, outdated, changedAtMs } = panelStatus({
    tab,
    mode,
    data,
    view,
    live,
    derived,
    sweepTab,
    fitting,
  });

  return (
    <section
      aria-labelledby={labelId}
      className="flex min-w-0 flex-col gap-2 rounded-xl border bg-card p-3 shadow-card"
    >
      <h2 id={labelId} className="sr-only">
        {text.panelLabel(index + 1)}
      </h2>
      <ChartPanelHead
        index={index}
        tab={tab}
        sweepTab={sweepTab}
        busy={busy}
        sweepTemperatureK={sweepTemperatureK}
        saveImage={
          view.empty === null ? { plotRef, sample, disabled: behind } : null
        }
      />
      <Failures failures={failures} />
      <TransportChart
        plotRef={plotRef}
        empty={view.empty}
        curves={view.curves}
        outdated={outdated}
        measurements={view.measurements}
        interpolated={view.interpolated}
        referenceLines={view.referenceLines}
        {...xAxisProps(view.xAxis, fitRange)}
        yAxisTitle={view.yAxisTitle}
        yLimit={view.yLimit ?? null}
        yAxisLog={view.yAxisLog}
        description={view.description}
        failedText={text.failed}
        beyondFitRange={beyond}
        timing={`chart:${tab}`}
        changedAtMs={changedAtMs}
      />
      <ChartNote note={view.note} />
    </section>
  );
};

const ChartPanel = memo(ChartPanelView);

/**
 * The charts glide to each answer, of a fit's iteration or of a slider's move, so that they move
 * smoothly between answers; the Result panel shows the computed answers. The glide is here, so
 * that its frames render the charts and nothing else on the page.
 */
const ChartGridView = () => {
  const panels = useSessionStore((state) => state.chartPanels);
  const live = useGlidingCurves(useProvidedLiveCurves(), useChartMotion());

  return (
    <div id="charts" className="grid grid-cols-1 gap-3 lg:grid-cols-2">
      {panels.map((_, index) => (
        <ChartPanel key={index} index={index} live={live} />
      ))}
    </div>
  );
};

export const ChartGrid = memo(ChartGridView);
