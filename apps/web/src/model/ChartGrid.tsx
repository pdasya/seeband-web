import { AlertCircleIcon, FileDownIcon } from "lucide-react";
import { useId, useMemo, useRef, useState } from "react";

import type { ApiError } from "@/api/errors";
import { carrierValidationMessage } from "@/model/explicitDpb";
import { compositionBands, isComposition } from "@/model/composition";
import { NETWORK_ERROR } from "@/api/errors";
import { useModels } from "@/api/queries";
import {
  chartFileName,
  SaveImageButton,
  TransportChart,
} from "@/charts/TransportChart";
import type { ChartFitRange } from "@/charts/figure";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { formatNumber, parseNumber } from "@/lib/numbers";
import { cn } from "@/lib/utils";
import {
  bandGapForTab,
  compositionEdgesForTab,
  CHART_TABS,
  chartTabView,
  derivedKind,
  drawsMeasuredCurves,
  ENERGY_IN_K,
  isQuantityTab,
  PAIRED_POINT_TABS,
  SWEEP_TABS,
  type ChartTabView,
} from "@/model/chartTabs";
import { chartCsv } from "@/model/chartData";
import { download } from "@/model/useExport";
import { retriesByItself } from "@/model/latestOnly";
import { fitModeOf } from "@/model/selection";
import type { LiveCalc, LiveCurves } from "@/model/useLiveCurves";
import { useSessionStore, type ChartTab } from "@/session/store";
import { STRINGS } from "@/strings";
import { plainSubscripts, Subscripted } from "@/lib/subscripts";

const { chart: text } = STRINGS;

const NOTHING: LiveCalc = { result: null, busy: false, error: null };

/** What a chart says of its faded curve beyond the fit range, for a screen reader and hover. */
export function beyondFitRange(
  fitRange: ChartFitRange | null,
): { label: string; description: string } | undefined {
  return fitRange === null
    ? undefined
    : {
        label: text.beyondFitRange.label,
        description: text.beyondFitRange.description(
          formatNumber(fitRange.minK),
          formatNumber(fitRange.maxK),
        ),
      };
}

/** What a chart says of a failed curve, in our own words. */
export function failureText(error: ApiError): string {
  switch (error.code) {
    case "validation_error":
      return carrierValidationMessage(error.details) ?? text.calcFailed;
    case "calculation_failed": {
      const messages: Record<string, string> = text.calculationDetails;
      const detail = error.details.find(({ code }) =>
        Object.hasOwn(messages, code),
      );
      return messages[detail?.code ?? ""] ?? text.noResult;
    }
    case "rate_limited":
      return retriesByItself(error) ? text.rateLimited : text.rateLimitedWait;
    // The server is busy, with the calculations of others or of this page, and says when to retry.
    case "calculation_busy":
    case "server_busy":
    case "client_calc_limit":
      return retriesByItself(error) ? text.busy : text.serverUnavailable;
    case NETWORK_ERROR:
      return text.networkError;
    default:
      return error.status >= 500 ? text.serverUnavailable : text.calcFailed;
  }
}

/** The highest temperature the doping sweep takes, as the server limits it. */
const SWEEP_MAX_K = 5000;

/**
 * The temperature of the Pisarenko and Jonker charts, taken when the field is left. Keyed by the
 * temperature, so that a new one from elsewhere starts a new draft.
 */
function SweepTemperatureField({ temperatureK }: { temperatureK: number }) {
  const setTemperature = useSessionStore((state) => state.setSweepTemperature);
  const [draft, setDraft] = useState(formatNumber(temperatureK));
  const [invalid, setInvalid] = useState(false);
  const errorId = useId();
  const commit = () => {
    const value = parseNumber(draft);
    if (value === null || value <= 0 || value > SWEEP_MAX_K) {
      setInvalid(true);
      return;
    }
    setInvalid(false);
    if (value !== temperatureK) setTemperature(value);
  };
  return (
    <label className="flex flex-none items-center gap-1 text-xs text-muted-foreground">
      <span aria-hidden="true">{text.sweepTemperature}</span>
      <Input
        className="h-7 w-16 px-2 text-[13px]"
        inputMode="decimal"
        autoComplete="off"
        aria-label={text.sweepTemperatureLabel}
        aria-invalid={invalid}
        aria-describedby={errorId}
        title={invalid ? text.sweepTemperatureInvalid : undefined}
        value={draft}
        onChange={(event) => {
          setDraft(event.target.value);
          setInvalid(false);
        }}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === "Enter") commit();
          if (event.key === "Escape") {
            setDraft(formatNumber(temperatureK));
            setInvalid(false);
          }
        }}
      />
      <span aria-hidden="true">{text.sweepTemperatureUnit}</span>
      {/* Always there, so that a screen reader hears the reason when it comes; the chart keeps
          its temperature meanwhile. */}
      <span id={errorId} role="status" className="sr-only">
        {invalid ? text.sweepTemperatureInvalid : ""}
      </span>
    </label>
  );
}

/** Saves the numbers a derived chart draws as a CSV, beside its image. */
function SaveDataButton({
  view,
  name,
  xAxisTitle,
}: {
  view: ChartTabView;
  name: string;
  xAxisTitle: string;
}) {
  const plainName = plainSubscripts(name);
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button
          variant="ghost"
          size="icon-sm"
          className="flex-none text-muted-foreground"
          aria-label={text.saveData(plainName)}
          onClick={() => {
            download(
              chartFileName(name, "csv"),
              chartCsv(view, xAxisTitle),
              "text/csv;charset=utf-8",
            );
          }}
        >
          <FileDownIcon aria-hidden="true" />
        </Button>
      </TooltipTrigger>
      <TooltipContent>{text.saveDataHint}</TooltipContent>
    </Tooltip>
  );
}

/** Whether a chart draws any number, so that its CSV is not a header alone. */
function hasNumbers(view: ChartTabView): boolean {
  return [
    ...view.curves,
    ...(view.measurements ? [view.measurements] : []),
  ].some(({ values }) =>
    values.some((value) => value !== null && Number.isFinite(value)),
  );
}

/** The derived charts, which save their numbers too; the measured quantities have the exports. */
function savesData(tab: ChartTab): boolean {
  return !isQuantityTab(tab) && tab !== "band_diagram";
}

/** One chart of the grid, with its own choice of what it shows. */
function ChartPanel({ index, live }: { index: number; live: LiveCurves }) {
  const { measured, diagram } = live;
  const labelId = useId();
  const { data: models } = useModels();
  const energy = models?.energy_display ?? ENERGY_IN_K;
  const tab = useSessionStore((state) => state.chartPanels[index] ?? "seebeck");
  const plotRef = useRef<HTMLDivElement>(null);
  const setPanel = useSessionStore((state) => state.setChartPanel);
  const data = useSessionStore((state) => state.data);
  const interpolation = useSessionStore((state) => state.interpolation);
  const parameters = useSessionStore((state) => state.parameters);
  const selection = useSessionStore((state) => state.selection);
  const sweepTemperatureK = useSessionStore((state) => state.sweepTemperatureK);
  const sweepTab = SWEEP_TABS.includes(tab);
  const minK = selection.minTemperatureK;
  const maxK = selection.maxTemperatureK;

  const mode = fitModeOf(
    models?.models.find(({ id }) => id === selection.model),
    selection.fitMode,
  );
  const kind = derivedKind(tab, mode);
  const derived = kind === null ? NOTHING : live.derived[kind];
  const bandGapK = bandGapForTab(tab, mode, parameters);
  // Only the measured quantities and the total of S draw the measured curves, so an answer for
  // them does not redraw the others.
  const measuredCurves =
    isQuantityTab(tab) ||
    tab === "bands" ||
    tab === "conductivity" ||
    PAIRED_POINT_TABS.includes(tab)
      ? measured.result
      : null;
  const diagramResult = tab === "band_diagram" ? diagram.result : null;
  const sweepResult = sweepTab ? live.sweep.result : null;
  const threeBand = isComposition(selection);
  const compositionList = useMemo(
    () =>
      compositionBands({
        model: selection.model,
        ...(selection.bands === undefined ? {} : { bands: selection.bands }),
      }),
    [selection.model, selection.bands],
  );
  const bandEdgesK = useMemo(
    () =>
      threeBand ? compositionEdgesForTab(tab, mode, parameters) : undefined,
    [threeBand, tab, mode, parameters],
  );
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
          temperatureRangeSet:
            selection.minTemperatureK !== null &&
            selection.maxTemperatureK !== null,
          fitRange:
            selection.minTemperatureK === null ||
            selection.maxTemperatureK === null
              ? null
              : {
                  minK: selection.minTemperatureK,
                  maxK: selection.maxTemperatureK,
                },
          scattering: selection.scattering,
          sweepTemperatureK,
          ...(threeBand
            ? {
                parameterization: "band_composition_v1" as const,
                bands: compositionList,
                ...(bandEdgesK !== undefined ? { bandEdgesK } : {}),
              }
            : {}),
          ...(selection.parameterization !== undefined &&
          selection.model === "dpb"
            ? {
                bandConfiguration: selection.bandConfiguration,
                parameterization: selection.parameterization,
              }
            : {}),
        },
        measuredCurves,
        derived.result,
        diagramResult,
        sweepResult,
      ),
    [
      tab,
      mode,
      data,
      interpolation,
      bandGapK,
      energy,
      selection.minTemperatureK,
      selection.maxTemperatureK,
      measuredCurves,
      derived.result,
      diagramResult,
      sweepResult,
      selection.scattering,
      sweepTemperatureK,
      selection.parameterization,
      selection.model,
      selection.bandConfiguration,
      threeBand,
      compositionList,
      bandEdgesK,
    ],
  );
  const fitRange = useMemo((): ChartFitRange | null => {
    return minK === null || maxK === null ? null : { minK, maxK };
  }, [minK, maxK]);

  // Only what this chart draws. An RMSE has its own note, and other curves end with their chart.
  const usesMeasured =
    drawsMeasuredCurves(tab, mode, data) ||
    (isQuantityTab(tab) && view.curves.length > 0);
  const onTab =
    tab === "band_diagram" ? diagram : sweepTab ? live.sweep : derived;
  // Each request the chart draws from says when it fails, so one failure hides no other.
  const failures = [
    ...new Set(
      [...(usesMeasured ? [measured] : []), onTab].flatMap(
        ({ error, result }) =>
          error === null
            ? []
            : [
                result === null
                  ? failureText(error)
                  : `${failureText(error)} ${text.lastCurveStays}`,
              ],
      ),
    ),
  ];
  const busy = (usesMeasured && measured.busy) || onTab.busy;
  // The chart shows the latest values once every curve it draws answers them: the earliest of
  // their times, or none while one still answers values already left.
  const drawnFrom = [...(usesMeasured ? [measured] : []), onTab].filter(
    ({ result }) => result !== null,
  );
  const changedAtMs = drawnFrom.some(({ changedAtMs }) => changedAtMs == null)
    ? null
    : Math.min(...drawnFrom.map(({ changedAtMs }) => changedAtMs ?? 0));

  return (
    <section
      aria-labelledby={labelId}
      className="flex min-w-0 flex-col gap-2 rounded-xl border bg-card p-3 shadow-card"
    >
      <h2 id={labelId} className="sr-only">
        {text.panelLabel(index + 1)}
      </h2>
      {/* One line, whatever it says, so the chart below never moves. A narrow chart with a
          temperature field takes a second line for its right end, as long as it shows it. */}
      <div
        className={cn(
          "flex min-w-0 items-center gap-2",
          sweepTab && "flex-wrap",
        )}
      >
        <Select
          value={tab}
          onValueChange={(value) => {
            setPanel(index, value as ChartTab);
          }}
        >
          <SelectTrigger
            size="sm"
            className="flex-none font-semibold"
            aria-label={text.panelSelect(index + 1)}
          >
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {CHART_TABS.map((option) => (
              <SelectItem key={option} value={option}>
                <Subscripted text={text.tabs[option]} />
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <div
          className={cn(
            "ml-auto flex items-center gap-2 text-xs whitespace-nowrap text-muted-foreground",
            sweepTab ? "flex-none" : "min-w-0",
          )}
        >
          {/* In the head, so a chart keeps its height while it waits. It keeps the room of its
              word while empty, so that its coming and going moves nothing beside it. */}
          <span
            role="status"
            className="inline-block min-w-[4.25rem] flex-none text-right"
          >
            {busy ? text.updating : ""}
          </span>
          {/* At the right end, as on Results, with nothing else left on the right. */}
          {sweepTab && (
            <SweepTemperatureField
              key={sweepTemperatureK}
              temperatureK={sweepTemperatureK}
            />
          )}
          {view.empty === null && savesData(tab) && hasNumbers(view) && (
            <SaveDataButton
              view={view}
              name={text.tabs[tab]}
              xAxisTitle={view.xAxis?.title ?? text.temperatureAxis}
            />
          )}
          {view.empty === null && (
            <SaveImageButton plotRef={plotRef} name={text.tabs[tab]} />
          )}
        </div>
      </div>
      {failures.map((failure) => (
        <Alert key={failure} variant="destructive">
          <AlertCircleIcon aria-hidden="true" />
          <AlertDescription>
            <Subscripted text={failure} />
          </AlertDescription>
        </Alert>
      ))}
      <TransportChart
        plotRef={plotRef}
        empty={view.empty}
        curves={view.curves}
        measurements={view.measurements}
        interpolated={view.interpolated}
        referenceLines={view.referenceLines}
        fitRange={view.xAxis === undefined ? fitRange : null}
        xAxisTitle={view.xAxis?.title ?? text.temperatureAxis}
        xAxisScale={view.xAxis?.scale ?? true}
        xAxisSpan={view.xAxis?.span ?? null}
        xAxisLog={view.xAxis?.log ?? false}
        yAxisTitle={view.yAxisTitle}
        yLimit={view.yLimit ?? null}
        yAxisLog={view.yAxisLog}
        description={view.description}
        failedText={text.failed}
        beyondFitRange={beyondFitRange(fitRange)}
        timing={`chart:${tab}`}
        changedAtMs={drawnFrom.length === 0 ? null : changedAtMs}
      />
      {view.note !== null && (
        <p className="m-0 text-xs text-muted-foreground">
          <Subscripted text={view.note} />
        </p>
      )}
    </section>
  );
}

/** Four charts, each with its own choice, as the design draws them. */
export function ChartGrid({ live }: { live: LiveCurves }) {
  const panels = useSessionStore((state) => state.chartPanels);
  return (
    <div id="charts" className="grid grid-cols-1 gap-3 lg:grid-cols-2">
      {panels.map((_, index) => (
        <ChartPanel key={index} index={index} live={live} />
      ))}
    </div>
  );
}
