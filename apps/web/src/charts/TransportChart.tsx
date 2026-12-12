import { ChartLineIcon } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  buildFigure,
  CHART_HEIGHT_PX,
  curveColor,
  PLOT_CONFIG,
  readChartTheme,
  type ChartCurve,
  type ChartFitRange,
  type ChartMeasurements,
  type ReferenceLine,
  type YLimit,
  hasCurveBeyond,
} from "@/charts/figure";

/** A dragged end of the fit range, in K, with the other end undefined. */
export type FitRangeHandler = (minK?: number, maxK?: number) => void;

/** The drawing as Plotly leaves it, with the x axis's place and scale. */
type PlotElement = HTMLDivElement & {
  _fullLayout?: {
    _size: { t: number; h: number };
    xaxis?: {
      _offset: number;
      _length: number;
      l2p: (value: number) => number;
      p2l: (px: number) => number;
    };
  };
};

/** The plot area in the chart's pixels, and the temperature at each. */
interface PlotAxis {
  left: number;
  width: number;
  top: number;
  height: number;
  toPx: (kelvin: number) => number;
  toK: (px: number) => number;
}

// The keys that move an end of the fit range, in K: Shift moves it farther.
const HANDLE_STEP_K = 10;
const HANDLE_BIG_STEP_K = 50;

/**
 * One end of the fit range as a line to drag across the chart, or to move with the arrow keys. It
 * moves with the pointer and sets the range where it is let go.
 */
function FitRangeHandle({
  axis,
  kelvin,
  label,
  min,
  max,
  onSet,
}: {
  axis: PlotAxis;
  kelvin: number;
  label: string;
  min: number;
  max: number;
  onSet: (kelvin: number) => void;
}) {
  const [dragged, setDragged] = useState<number | null>(null);
  const shown = dragged ?? kelvin;
  const clamp = (value: number) => Math.min(max, Math.max(min, value));
  const px = Math.min(
    axis.left + axis.width,
    Math.max(axis.left, axis.toPx(shown)),
  );
  return (
    <div
      role="slider"
      tabIndex={0}
      aria-label={label}
      aria-valuemin={Math.round(min)}
      aria-valuemax={Math.round(max)}
      aria-valuenow={Math.round(shown)}
      aria-valuetext={`${String(Math.round(shown))} K`}
      className="group absolute flex w-3 -translate-x-1/2 cursor-ew-resize touch-none justify-center outline-none"
      style={{ left: px, top: axis.top, height: axis.height }}
      onPointerDown={(event) => {
        event.currentTarget.setPointerCapture(event.pointerId);
        setDragged(shown);
      }}
      onPointerMove={(event) => {
        if (dragged === null) return;
        const box = event.currentTarget.parentElement?.getBoundingClientRect();
        if (box === undefined) return;
        setDragged(clamp(axis.toK(event.clientX - box.left)));
      }}
      onPointerUp={() => {
        if (dragged !== null) onSet(Math.round(dragged));
        setDragged(null);
      }}
      onKeyDown={(event) => {
        const step = event.shiftKey ? HANDLE_BIG_STEP_K : HANDLE_STEP_K;
        const by =
          event.key === "ArrowLeft" || event.key === "ArrowDown"
            ? -step
            : event.key === "ArrowRight" || event.key === "ArrowUp"
              ? step
              : 0;
        if (by === 0) return;
        event.preventDefault();
        onSet(Math.round(clamp(kelvin + by)));
      }}
    >
      <span className="h-full border-l-2 border-dotted border-[var(--color-zinc-500)] group-hover:border-foreground group-focus-visible:border-ring" />
    </div>
  );
}

import { loadPlotly, type PlotlyModule } from "@/charts/loadPlotly";
import { plainSubscripts, Subscripted } from "@/lib/subscripts";
import { measureSince } from "@/model/timing";
import { STRINGS } from "@/strings";

const NO_REFERENCE_LINES: readonly ReferenceLine[] = [];

interface EmptyState {
  title: string;
  text: string;
}

export interface TransportChartProps {
  /** When set, this shows instead of a chart, and Plotly does not load. */
  empty?: EmptyState | null;
  curves: readonly ChartCurve[];
  measurements?: ChartMeasurements | null;
  /** Shown and hidden together with the measurements, as they stand for them. */
  interpolated?: ChartMeasurements | null;
  fitRange?: ChartFitRange | null;
  referenceLines?: readonly ReferenceLine[];
  xAxisTitle: string;
  xAxisScale?: boolean | undefined;
  xAxisSpan?: readonly [number, number] | null | undefined;
  yAxisTitle: string;
  /** The y axis's widest span, past which curves are cut. */
  yLimit?: YLimit | null | undefined;
  /** Makes the fit range's ends lines to drag, each reporting where it was left. */
  onFitRange?: FitRangeHandler | undefined;
  /** What a screen reader says about the chart, as it cannot read the drawing. */
  description: string;
  /** Shown if Plotly cannot load, or cannot draw this data. */
  failedText: string;
  /**
   * Says what the faded curve beyond the fit range is: `label` in its hover text, and
   * `description` added to what a screen reader says, while any curve reaches beyond the range.
   */
  beyondFitRange?: { label: string; description: string } | undefined;
  /**
   * Names the chart's User Timing entries: `<timing>:draw` for each drawing, and
   * `<timing>:change-to-paint` from `changedAtMs`, when the values it shows were set, to the first
   * frame after the drawing that shows them. Without it nothing is timed.
   */
  timing?: string | undefined;
  changedAtMs?: number | null | undefined;
}

function ChartEmptyState({ title, text }: EmptyState) {
  return (
    <div className="flex min-h-[340px] flex-col items-center justify-center gap-2 rounded-lg border border-dashed p-6 text-center">
      <div className="flex size-10 items-center justify-center rounded-full bg-muted text-muted-foreground">
        <ChartLineIcon className="size-[18px]" aria-hidden="true" />
      </div>
      <div className="font-semibold">
        <Subscripted text={title} />
      </div>
      <div className="max-w-[420px] text-muted-foreground">
        <Subscripted text={text} />
      </div>
    </div>
  );
}

function Legend({
  curves,
  measurementsLabel,
  interpolatedLabel,
}: {
  curves: readonly ChartCurve[];
  measurementsLabel: string | null;
  interpolatedLabel: string | null;
}) {
  if (curves.length === 0 && measurementsLabel === null) {
    return null;
  }
  return (
    <ul className="m-0 flex list-none flex-wrap gap-4 p-0 text-xs text-muted-foreground">
      {measurementsLabel !== null && (
        <li className="inline-flex items-center gap-1.5">
          <span
            aria-hidden="true"
            className="inline-block size-2 rounded-full border-[1.5px] border-foreground bg-background"
          />
          <Subscripted text={measurementsLabel} />
        </li>
      )}
      {interpolatedLabel !== null && (
        <li className="inline-flex items-center gap-1.5">
          <span
            aria-hidden="true"
            className="inline-block size-2 rounded-full"
            style={{ backgroundColor: "var(--accent-orange)" }}
          />
          <Subscripted text={interpolatedLabel} />
        </li>
      )}
      {curves.map((curve, index) => (
        <li key={curve.id} className="inline-flex items-center gap-1.5">
          <span
            aria-hidden="true"
            className="inline-block h-0 w-4 border-t-2"
            style={{
              borderTopColor: `var(--accent-${curveColor(curve, index)})`,
              borderTopStyle: curve.dashed === true ? "dashed" : "solid",
            }}
          />
          <Subscripted text={curve.label} />
        </li>
      ))}
    </ul>
  );
}

function Plot({
  curves,
  measurements,
  interpolated,
  fitRange,
  referenceLines,
  xAxisTitle,
  xAxisScale,
  xAxisSpan,
  yAxisTitle,
  yLimit,
  onFitRange,
  description,
  failedText,
  outsideRangeLabel,
  timing,
  changedAtMs,
}: {
  curves: readonly ChartCurve[];
  measurements: ChartMeasurements | null;
  interpolated: ChartMeasurements | null;
  fitRange: ChartFitRange | null;
  referenceLines: readonly ReferenceLine[];
  xAxisTitle: string;
  xAxisScale?: boolean | undefined;
  xAxisSpan?: readonly [number, number] | null | undefined;
  yAxisTitle: string;
  yLimit?: YLimit | null | undefined;
  onFitRange?: FitRangeHandler | undefined;
  description: string;
  failedText: string;
  outsideRangeLabel: string | undefined;
  timing?: string | undefined;
  changedAtMs?: number | null | undefined;
}) {
  const container = useRef<HTMLDivElement>(null);
  // Read when a drawing ends, so that a new time alone does not draw again.
  const changedAt = useRef<number | null>(null);
  const painted = useRef<number | null>(null);
  // Before the drawing's effect, which reads it once the drawing ends.
  useEffect(() => {
    changedAt.current = changedAtMs ?? null;
  }, [changedAtMs]);
  const [plotly, setPlotly] = useState<PlotlyModule | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let current = true;
    loadPlotly().then(
      (module) => {
        if (current) {
          setPlotly(module);
        }
      },
      () => {
        if (current) {
          setFailed(true);
        }
      },
    );
    return () => {
      current = false;
    };
  }, []);

  const input = useMemo(
    () => ({
      curves,
      measurements,
      interpolated,
      fitRange,
      referenceLines,
      xAxisTitle,
      xAxisScale,
      xAxisSpan,
      yAxisTitle,
      outsideRangeLabel,
      yLimit,
    }),
    [
      curves,
      measurements,
      interpolated,
      fitRange,
      referenceLines,
      xAxisTitle,
      xAxisScale,
      xAxisSpan,
      yAxisTitle,
      outsideRangeLabel,
      yLimit,
    ],
  );

  // Where the plot area lies, to place the fit range's handles; measured after each drawing.
  const [axis, setAxis] = useState<PlotAxis | null>(null);
  const measure = () => {
    const element = container.current as PlotElement | null;
    const full = element?._fullLayout;
    const xa = full?.xaxis;
    if (full === undefined || xa === undefined) return;
    setAxis({
      left: xa._offset,
      width: xa._length,
      top: full._size.t,
      height: full._size.h,
      toPx: (kelvin) => xa._offset + xa.l2p(kelvin),
      toK: (px) => xa.p2l(px - xa._offset),
    });
  };

  // `react` updates the existing drawing, so that a moving slider stays smooth.
  useEffect(() => {
    const element = container.current;
    if (plotly === null || element === null) {
      return;
    }
    // An error thrown here would otherwise take the whole page with it.
    const startedAtMs = performance.now();
    Promise.resolve()
      .then(() => {
        const { data, layout } = buildFigure(input, readChartTheme(element));
        return plotly.react(element, data, layout, PLOT_CONFIG);
      })
      .then(() => {
        measure();
        if (timing === undefined) {
          return;
        }
        measureSince(`${timing}:draw`, startedAtMs);
        const since = changedAt.current;
        if (since !== null && since !== painted.current) {
          painted.current = since;
          // The second frame starts after the first one, which shows the drawing, is painted.
          requestAnimationFrame(() => {
            requestAnimationFrame(() => {
              measureSince(`${timing}:change-to-paint`, since);
            });
          });
        }
      })
      .catch(() => {
        setFailed(true);
      });
  }, [plotly, input, timing]);

  useEffect(() => {
    const element = container.current;
    if (plotly === null || element === null) {
      return;
    }
    return () => {
      plotly.purge(element);
    };
  }, [plotly]);

  if (failed) {
    return (
      <Alert variant="destructive">
        <AlertDescription>{failedText}</AlertDescription>
      </Alert>
    );
  }
  const editable =
    onFitRange !== undefined && fitRange !== null && axis !== null;
  return (
    <div className="relative">
      <div
        ref={container}
        role="img"
        aria-label={plainSubscripts(description)}
        style={{ minHeight: CHART_HEIGHT_PX }}
      />
      {editable && (
        <>
          <FitRangeHandle
            axis={axis}
            kelvin={fitRange.minK}
            label={STRINGS.chart.fitRangeStart}
            min={1}
            max={fitRange.maxK - 1}
            onSet={(kelvin) => {
              onFitRange(kelvin, undefined);
            }}
          />
          <FitRangeHandle
            axis={axis}
            kelvin={fitRange.maxK}
            label={STRINGS.chart.fitRangeEnd}
            min={fitRange.minK + 1}
            max={Math.max(fitRange.minK + 1, axis.toK(axis.left + axis.width))}
            onSet={(kelvin) => {
              onFitRange(undefined, kelvin);
            }}
          />
        </>
      )}
    </div>
  );
}

/**
 * A chart of a quantity against temperature: measurements, model curves, the area outside the fit
 * range, and reference lines. All text comes in as props, for i18n.
 */
export function TransportChart({
  empty = null,
  curves,
  measurements = null,
  interpolated = null,
  fitRange = null,
  referenceLines = NO_REFERENCE_LINES,
  xAxisTitle,
  xAxisScale,
  xAxisSpan,
  yAxisTitle,
  yLimit,
  onFitRange,
  description,
  failedText,
  beyondFitRange,
  timing,
  changedAtMs,
}: TransportChartProps) {
  if (empty !== null) {
    return <ChartEmptyState title={empty.title} text={empty.text} />;
  }
  return (
    <figure className="m-0 flex flex-col gap-2">
      <Legend
        curves={curves}
        measurementsLabel={measurements?.label ?? null}
        interpolatedLabel={interpolated?.label ?? null}
      />
      <Plot
        curves={curves}
        measurements={measurements}
        interpolated={interpolated}
        fitRange={fitRange}
        referenceLines={referenceLines}
        xAxisTitle={xAxisTitle}
        xAxisScale={xAxisScale}
        xAxisSpan={xAxisSpan}
        yAxisTitle={yAxisTitle}
        yLimit={yLimit}
        onFitRange={onFitRange}
        description={
          beyondFitRange !== undefined && hasCurveBeyond(curves, fitRange)
            ? `${description}. ${beyondFitRange.description}`
            : description
        }
        failedText={failedText}
        outsideRangeLabel={beyondFitRange?.label}
        timing={timing}
        changedAtMs={changedAtMs}
      />
    </figure>
  );
}
