import { ChartLineIcon, SaveIcon } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type RefObject } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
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
import { loadPlotly, type PlotlyModule } from "@/charts/loadPlotly";
import type { Data, Layout } from "plotly.js";
import { plainSubscripts, Subscripted } from "@/lib/subscripts";
import { measureSince } from "@/model/timing";
import { STRINGS } from "@/strings";

const NO_REFERENCE_LINES: readonly ReferenceLine[] = [];

function slug(text: string): string {
  return plainSubscripts(text)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
}

// The sample's part of a file name, kept short, as some systems limit a name's length.
const SAMPLE_SLUG_LENGTH = 60;

/**
 * A chart's file name, in plain letters only, as some browsers drop a name with others. A sample's
 * name goes first, so that pictures of one sample sort together.
 */
export function chartFileName(
  name: string,
  extension: string,
  sample?: string | null,
): string {
  const sampleSlug = slug(sample ?? "")
    .slice(0, SAMPLE_SLUG_LENGTH)
    .replace(/-$/, "");
  const parts = [sampleSlug, slug(name)].filter((part) => part !== "");
  return `seeband-${parts.join("-")}.${extension}`;
}

/**
 * The longest start of `text` that fits `widthPx` as `measure` gives widths, with "…" where it is
 * cut; text that fits stays whole.
 */
export function fitToWidth(
  text: string,
  widthPx: number,
  measure: (text: string) => number,
): string {
  if (measure(text) <= widthPx) return text;
  const characters = [...text];
  let low = 0;
  let high = characters.length;
  while (low < high) {
    const middle = Math.ceil((low + high) / 2);
    if (measure(`${characters.slice(0, middle).join("")}…`) <= widthPx) {
      low = middle;
    } else {
      high = middle - 1;
    }
  }
  return `${characters.slice(0, low).join("")}…`;
}

/** Text as Plotly shows it, so that a name with "<" or "&" is not read as markup. */
export function plotlyPlainText(text: string): string {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

function textMeasure(font: string): (text: string) => number {
  const context = document.createElement("canvas").getContext("2d");
  // Without a canvas, as in a test, an average width per character stands in.
  if (context === null) return (text) => text.length * 8;
  context.font = font;
  return (text) => context.measureText(text).width;
}

// The sample's name in a saved picture: a line above the legend.
const SAMPLE_FONT_SIZE_PX = 13;
const SAMPLE_HEIGHT_PX = 22;
// Room left at the right edge, as a browser's text can differ a little from the measured width.
const SAMPLE_SLACK_PX = 16;

/**
 * Saves the chart as drawn, at twice its size on screen and named after it, with its legend, which
 * the page shows beside the drawing. A faded part beyond the fit range has no entry of its own.
 */
async function saveImage(
  element: HTMLDivElement | null,
  name: string,
  sample: string | null,
): Promise<boolean> {
  const drawn = element as
    (HTMLDivElement & { data?: Data[]; layout?: Partial<Layout> }) | null;
  // Not drawn yet, or the drawing failed: nothing to save.
  if (drawn?.data === undefined || drawn.layout === undefined) return false;
  const plotly = await loadPlotly();
  const width = drawn.clientWidth;
  const sampleHeight = sample === null ? 0 : SAMPLE_HEIGHT_PX;
  const height = drawn.clientHeight + LEGEND_HEIGHT_PX + sampleHeight;
  const margin = drawn.layout.margin ?? {};
  const theme = readChartTheme(drawn);
  const family = theme.fontFamily || "sans-serif";
  // The web font must be in before text is measured with it.
  if (sample !== null) await (document.fonts as FontFaceSet | undefined)?.ready;
  // The name starts where the legend does and stops at the picture's right edge.
  const sampleText =
    sample === null
      ? null
      : fitToWidth(
          sample,
          width - (margin.l ?? 0) - SAMPLE_SLACK_PX,
          textMeasure(`600 ${String(SAMPLE_FONT_SIZE_PX)}px ${family}`),
        );
  const url = await plotly.toImage(
    {
      data: drawn.data.map((trace) => ({
        ...trace,
        // A trace kept out of the legend on screen, such as a limit of L, stays out of it here.
        showlegend:
          !("showlegend" in trace && trace.showlegend === false) &&
          (!("opacity" in trace) || trace.opacity === 1),
      })),
      layout: {
        ...drawn.layout,
        width,
        height,
        showlegend: true,
        legend: { orientation: "h", x: 0, y: 1, yanchor: "bottom" },
        margin: {
          ...margin,
          t: (margin.t ?? 10) + LEGEND_HEIGHT_PX + sampleHeight,
        },
        annotations: [
          ...(drawn.layout.annotations ?? []),
          ...(sampleText === null
            ? []
            : [
                {
                  // Plain text: a file name is not markup.
                  text: plotlyPlainText(sampleText),
                  xref: "paper" as const,
                  yref: "paper" as const,
                  x: 0,
                  y: 1,
                  xanchor: "left" as const,
                  yanchor: "bottom" as const,
                  yshift: LEGEND_HEIGHT_PX + 4,
                  showarrow: false,
                  font: {
                    family,
                    size: SAMPLE_FONT_SIZE_PX,
                    weight: 600,
                    color: theme.titleText,
                  },
                },
              ]),
        ],
      },
    },
    { format: "png", width, height, scale: 2 },
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = chartFileName(name, "png", sample);
  link.click();
  return true;
}

/** Saves the chart its `plotRef` draws as a picture; its tooltip says so. */
export function SaveImageButton({
  plotRef,
  name,
  sample = null,
}: {
  plotRef: RefObject<HTMLDivElement | null>;
  /** The chart's name, for the file and a screen reader. */
  name: string;
  /** The sample's name, shown above the legend in the picture and put in the file name. */
  sample?: string | null | undefined;
}) {
  const [failed, setFailed] = useState(false);
  return (
    <>
      <Tooltip>
        <TooltipTrigger asChild>
          <Button
            variant="ghost"
            size="icon-sm"
            className="flex-none text-muted-foreground"
            aria-label={plainSubscripts(STRINGS.chart.saveImage(name))}
            onClick={() => {
              setFailed(false);
              saveImage(plotRef.current, name, sample).then(
                (saved) => {
                  setFailed(!saved);
                },
                () => {
                  setFailed(true);
                },
              );
            }}
          >
            <SaveIcon aria-hidden="true" />
          </Button>
        </TooltipTrigger>
        <TooltipContent>{STRINGS.chart.saveImageHint}</TooltipContent>
      </Tooltip>
      {/* Always there, so a screen reader hears a failure when it comes. */}
      <span role="status" className="text-xs text-destructive empty:hidden">
        {failed ? STRINGS.chart.saveImageFailed : ""}
      </span>
    </>
  );
}

// Room above the drawing for the legend in a saved picture.
const LEGEND_HEIGHT_PX = 28;

interface EmptyState {
  title: string;
  text: string;
}

export interface TransportChartProps {
  /** When set, this shows instead of a chart, and Plotly does not load. */
  empty?: EmptyState | null;
  /** The drawing's element, for a `SaveImageButton` beside the chart's title. */
  plotRef?: RefObject<HTMLDivElement | null> | undefined;
  curves: readonly ChartCurve[];
  measurements?: ChartMeasurements | null;
  /** Shown and hidden together with the measurements, as they stand for them. */
  interpolated?: ChartMeasurements | null;
  fitRange?: ChartFitRange | null;
  referenceLines?: readonly ReferenceLine[];
  xAxisTitle: string;
  xAxisScale?: boolean | undefined;
  xAxisSpan?: readonly [number, number] | null | undefined;
  /** A logarithmic x axis, for an axis that is not temperature. */
  xAxisLog?: boolean | undefined;
  yAxisTitle: string;
  /** The y axis's widest span, past which curves are cut. */
  yLimit?: YLimit | null | undefined;
  /** A logarithmic y axis, for values that span decades. */
  yAxisLog?: boolean | undefined;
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
  references,
  measurementsLabel,
  interpolatedLabel,
}: {
  curves: readonly ChartCurve[];
  /** Reference curves named here rather than on the chart. */
  references: readonly ReferenceLine[];
  measurementsLabel: string | null;
  interpolatedLabel: string | null;
}) {
  if (
    curves.length === 0 &&
    references.length === 0 &&
    measurementsLabel === null
  ) {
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
              borderTopStyle:
                curve.dotted === true
                  ? "dotted"
                  : curve.dashed === true
                    ? "dashed"
                    : "solid",
            }}
          />
          <Subscripted text={curve.label} />
        </li>
      ))}
      {references.map((line) => (
        <li key={line.label} className="inline-flex items-center gap-1.5">
          <span
            aria-hidden="true"
            className="inline-block h-0 w-4 border-t border-dashed border-muted-foreground"
          />
          <Subscripted text={line.label} />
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
  xAxisLog,
  yAxisTitle,
  yLimit,
  yAxisLog,
  description,
  failedText,
  outsideRangeLabel,
  timing,
  changedAtMs,
  plotRef,
}: {
  curves: readonly ChartCurve[];
  measurements: ChartMeasurements | null;
  interpolated: ChartMeasurements | null;
  fitRange: ChartFitRange | null;
  referenceLines: readonly ReferenceLine[];
  xAxisTitle: string;
  xAxisScale?: boolean | undefined;
  xAxisSpan?: readonly [number, number] | null | undefined;
  xAxisLog?: boolean | undefined;
  yAxisTitle: string;
  yLimit?: YLimit | null | undefined;
  yAxisLog?: boolean | undefined;
  description: string;
  failedText: string;
  outsideRangeLabel: string | undefined;
  timing?: string | undefined;
  changedAtMs?: number | null | undefined;
  /** The drawing's element, for a picture of it. */
  plotRef: RefObject<HTMLDivElement | null>;
}) {
  const container = plotRef;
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
      xAxisLog,
      yAxisTitle,
      yAxisLog,
      outsideRangeLabel,
      yLimit,
    }),
    [
      xAxisLog,
      curves,
      measurements,
      interpolated,
      fitRange,
      referenceLines,
      xAxisTitle,
      xAxisScale,
      xAxisSpan,
      yAxisTitle,
      yAxisLog,
      outsideRangeLabel,
      yLimit,
    ],
  );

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
  }, [plotly, input, timing, container]);

  useEffect(() => {
    const element = container.current;
    if (plotly === null || element === null) {
      return;
    }
    return () => {
      plotly.purge(element);
    };
  }, [plotly, container]);

  if (failed) {
    return (
      <Alert variant="destructive">
        <AlertDescription>{failedText}</AlertDescription>
      </Alert>
    );
  }
  return (
    <div
      ref={container}
      role="img"
      aria-label={plainSubscripts(description)}
      style={{ minHeight: CHART_HEIGHT_PX }}
    />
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
  xAxisLog,
  yAxisTitle,
  yLimit,
  yAxisLog,
  description,
  failedText,
  beyondFitRange,
  timing,
  changedAtMs,
  plotRef: givenRef,
}: TransportChartProps) {
  const ownRef = useRef<HTMLDivElement>(null);
  const plotRef = givenRef ?? ownRef;
  if (empty !== null) {
    return <ChartEmptyState title={empty.title} text={empty.text} />;
  }
  return (
    <figure className="m-0 flex flex-col gap-2">
      <Legend
        curves={curves}
        references={referenceLines.filter(
          (line) => line.curve !== undefined && line.inLegend === true,
        )}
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
        xAxisLog={xAxisLog}
        yAxisTitle={yAxisTitle}
        yLimit={yLimit}
        yAxisLog={yAxisLog}
        description={
          beyondFitRange !== undefined && hasCurveBeyond(curves, fitRange)
            ? `${description}. ${beyondFitRange.description}`
            : description
        }
        failedText={failedText}
        outsideRangeLabel={beyondFitRange?.label}
        timing={timing}
        changedAtMs={changedAtMs}
        plotRef={plotRef}
      />
    </figure>
  );
}
