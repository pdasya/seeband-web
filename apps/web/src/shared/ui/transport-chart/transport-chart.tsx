import { ChartLineIcon, SaveIcon } from "lucide-react";
import type { Data, Layout } from "plotly.js";
import {
  memo,
  type RefObject,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import { plainSubscripts, Subscripted } from "../../lib/subscripts";
import { useDarkTheme } from "../../lib/theme";
import { measureSince } from "../../lib/timing";
import { Alert, AlertDescription } from "../alert";
import { Button } from "../button";
import { Tooltip, TooltipContent, TooltipTrigger } from "../tooltip";
import {
  buildFigure,
  CHART_HEIGHT_PX,
  type ChartCurve,
  type ChartFitRange,
  type ChartMeasurements,
  type ChartTheme,
  chartThemeOf,
  curveColor,
  type FigureInput,
  hasCurveBeyond,
  OUTDATED_OPACITY,
  PLOT_CONFIG,
  readLightChartTheme,
  type ReferenceLine,
  type YLimit,
} from "./figure";
import { createFrameDraw } from "./frame-draw";
import { loadPlotly, type PlotlyModule } from "./load-plotly";
import { CHART_STRINGS } from "./strings";

const NO_REFERENCE_LINES: readonly ReferenceLine[] = [];

const slug = (text: string): string =>
  plainSubscripts(text)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");

// The sample's part of a file name, kept short, as some systems limit a name's length.
const SAMPLE_SLUG_LENGTH = 60;

/**
 * ASCII letters only, as some browsers drop others; sample first, so its pictures sort together.
 */
export const chartFileName = (
  name: string,
  extension: string,
  sample?: string | null,
): string => {
  const sampleSlug = slug(sample ?? "")
    .slice(0, SAMPLE_SLUG_LENGTH)
    .replace(/-$/, "");
  const parts = [sampleSlug, slug(name)].filter((part) => part !== "");

  return `seeband-${parts.join("-")}.${extension}`;
};

export const fitToWidth = (
  text: string,
  widthPx: number,
  measure: (text: string) => number,
): string => {
  if (measure(text) <= widthPx) {
    return text;
  }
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
};

export const plotlyPlainText = (text: string): string =>
  text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");

const textMeasure = (font: string): ((text: string) => number) => {
  const context = document.createElement("canvas").getContext("2d");

  // Without a canvas, as in a test, an average width per character stands in.
  if (context === null) {
    return (text) => text.length * 8;
  }
  context.font = font;

  return (text) => context.measureText(text).width;
};

const SAMPLE_FONT_SIZE_PX = 13;
const SAMPLE_HEIGHT_PX = 22;
// Room left at the right edge, as a browser's text can differ a little from the measured width.
const SAMPLE_SLACK_PX = 16;

type DrawnChart = HTMLDivElement & {
  data?: Data[];
  layout?: Partial<Layout>;
  /** What was drawn, so that a saved picture can be drawn again in the light theme. */
  figureInput?: FigureInput;
};

const sampleAnnotations = (
  sampleText: string | null,
  family: string,
  color: string,
) =>
  sampleText === null
    ? []
    : [
        {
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
            color,
          },
        },
      ];

/**
 * What is on screen, drawn again in the light theme: the axes keep the ranges the user zoomed to,
 * which Plotly keeps in the drawn layout only.
 */
const lightFigure = (
  input: FigureInput,
  theme: ChartTheme,
  shown: Partial<Layout>,
): { data: Data[]; layout: Partial<Layout> } => {
  const { data, layout } = buildFigure(input, theme);
  const view = (axis: "xaxis" | "yaxis") => ({
    ...layout[axis],
    ...(shown[axis]?.range === undefined
      ? {}
      : { range: shown[axis].range, autorange: shown[axis].autorange }),
  });

  return {
    data,
    layout: { ...layout, xaxis: view("xaxis"), yaxis: view("yaxis") },
  };
};

const imageTraces = (data: Data[]): Data[] =>
  data.map((trace) => ({
    ...trace,
    showlegend:
      !("showlegend" in trace && trace.showlegend === false) &&
      (!("opacity" in trace) || trace.opacity === 1),
  }));

interface ImageSize {
  width: number;
  height: number;
  sampleHeight: number;
}

const imageLayout = (
  layout: Partial<Layout>,
  { width, height, sampleHeight }: ImageSize,
  sample: ReturnType<typeof sampleAnnotations>,
): Partial<Layout> => {
  const margin = layout.margin ?? {};

  return {
    ...layout,
    width,
    height,
    showlegend: true,
    legend: { orientation: "h", x: 0, y: 1, yanchor: "bottom" },
    margin: {
      ...margin,
      t: (margin.t ?? 10) + LEGEND_HEIGHT_PX + sampleHeight,
    },
    annotations: [...(layout.annotations ?? []), ...sample],
  };
};

const sampleWidthPx = (layout: Partial<Layout>, width: number): number =>
  width - (layout.margin?.l ?? 0) - SAMPLE_SLACK_PX;

const saveImage = async (
  element: HTMLDivElement | null,
  name: string,
  sample: string | null,
): Promise<boolean> => {
  const drawn = element as DrawnChart | null;

  if (drawn?.data === undefined || drawn.layout === undefined) {
    return false;
  }
  const plotly = await loadPlotly();
  const width = drawn.clientWidth;
  const sampleHeight = sample === null ? 0 : SAMPLE_HEIGHT_PX;
  const height = drawn.clientHeight + LEGEND_HEIGHT_PX + sampleHeight;
  const theme = readLightChartTheme(drawn);
  const family = theme.fontFamily || "sans-serif";
  const figure =
    drawn.figureInput === undefined
      ? { data: drawn.data, layout: drawn.layout }
      : lightFigure(drawn.figureInput, theme, drawn.layout);

  // The web font must be in before text is measured with it.
  if (sample !== null) {
    await (document.fonts as FontFaceSet | undefined)?.ready;
  }
  const sampleText =
    sample === null
      ? null
      : fitToWidth(
          sample,
          sampleWidthPx(drawn.layout, width),
          textMeasure(`600 ${String(SAMPLE_FONT_SIZE_PX)}px ${family}`),
        );
  const url = await plotly.toImage(
    {
      data: imageTraces(figure.data),
      layout: imageLayout(
        figure.layout,
        { width, height, sampleHeight },
        sampleAnnotations(sampleText, family, theme.titleText),
      ),
    },
    { format: "png", width, height, scale: 2 },
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = chartFileName(name, "png", sample);
  link.click();

  return true;
};

export const SaveImageButton = ({
  plotRef,
  name,
  sample = null,
  disabled = false,
}: {
  plotRef: RefObject<HTMLDivElement | null>;
  name: string;
  sample?: string | null | undefined;
  /** While the chart does not yet show the current values. */
  disabled?: boolean;
}) => {
  const [failed, setFailed] = useState(false);

  return (
    <>
      <Tooltip>
        <TooltipTrigger asChild>
          <Button
            variant="ghost"
            size="icon-sm"
            className="flex-none text-muted-foreground"
            aria-label={plainSubscripts(CHART_STRINGS.chart.saveImage(name))}
            disabled={disabled}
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
        <TooltipContent>{CHART_STRINGS.chart.saveImageHint}</TooltipContent>
      </Tooltip>
      {/* Always there, so a screen reader hears a failure when it comes. */}
      <span role="status" className="text-xs text-destructive empty:hidden">
        {failed ? CHART_STRINGS.chart.saveImageFailed : ""}
      </span>
    </>
  );
};

const LEGEND_HEIGHT_PX = 28;

interface EmptyState {
  title: string;
  text: string;
}

export interface TransportChartProps {
  empty?: EmptyState | null;
  plotRef?: RefObject<HTMLDivElement | null> | undefined;
  curves: readonly ChartCurve[];
  measurements?: ChartMeasurements | null;
  interpolated?: ChartMeasurements | null;
  fitRange?: ChartFitRange | null;
  referenceLines?: readonly ReferenceLine[];
  xAxisTitle: string;
  xAxisScale?: boolean | undefined;
  xAxisSpan?: readonly [number, number] | null | undefined;
  xAxisLog?: boolean | undefined;
  yAxisTitle: string;
  yLimit?: YLimit | null | undefined;
  yAxisLog?: boolean | undefined;
  /** The curves are of earlier values: they and their legend show pale. */
  outdated?: boolean | undefined;
  description: string;
  failedText: string;
  beyondFitRange?: { label: string; description: string } | undefined;
  /**
   * Names the chart's User Timing entries: `<timing>:draw` for each drawing, and
   * `<timing>:change-to-paint` from `changedAtMs`, when the values it shows were set, to the first
   * frame after the drawing that shows them. Without it nothing is timed.
   */
  timing?: string | undefined;
  changedAtMs?: number | null | undefined;
}

const ChartEmptyState = ({ title, text }: EmptyState) => (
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

const Legend = ({
  curves,
  outdated,
  references,
  measurementsLabel,
  interpolatedLabel,
}: {
  curves: readonly ChartCurve[];
  outdated: boolean;
  references: readonly ReferenceLine[];
  measurementsLabel: string | null;
  interpolatedLabel: string | null;
}) => {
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
        <li
          key={curve.id}
          className="inline-flex items-center gap-1.5"
          style={outdated ? { opacity: OUTDATED_OPACITY } : undefined}
        >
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
};

type FigureProps = Omit<FigureInput, "interpolated"> & {
  interpolated: ChartMeasurements | null;
};

/** Read when a drawing ends, so that a new time alone does not draw again. */
const useChangeTime = (changedAtMs: number | null | undefined) => {
  const changedAt = useRef<number | null>(null);
  const painted = useRef<number | null>(null);
  // Before the drawing's effect, which reads it once the drawing ends.
  useEffect(() => {
    changedAt.current = changedAtMs ?? null;
  }, [changedAtMs]);

  return { changedAt, painted };
};

const useLoadedPlotly = () => {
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

  return { plotly, failed, setFailed };
};

const useFigureInput = ({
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
  outdated,
}: FigureProps): FigureProps =>
  useMemo(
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
      outdated,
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
      outdated,
    ],
  );

const measurePaint = (
  timing: string,
  startedAtMs: number,
  { changedAt, painted }: ReturnType<typeof useChangeTime>,
) => {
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
};

const drawFigure = ({
  element,
  plotly,
  input,
  timing,
  change,
  setFailed,
}: {
  element: HTMLDivElement;
  plotly: PlotlyModule;
  input: FigureProps;
  timing: string | undefined;
  change: ReturnType<typeof useChangeTime>;
  setFailed: (failed: boolean) => void;
}) => {
  const startedAtMs = performance.now();
  // An error thrown here would otherwise take the whole page with it.
  try {
    const { data, layout } = buildFigure(input, chartThemeOf(element));
    plotly
      .react(element, data, layout, PLOT_CONFIG)
      .then(() => {
        // With the drawing it matches, as a save reads both.
        (element as DrawnChart).figureInput = input;

        if (timing !== undefined) {
          measurePaint(timing, startedAtMs, change);
        }
      })
      .catch(() => {
        setFailed(true);
      });
  } catch {
    setFailed(true);
  }
};

// `react` updates the existing drawing, so that a moving slider stays smooth.
const useDrawing = ({
  container,
  plotly,
  input,
  timing,
  changedAt,
  painted,
  setFailed,
}: ReturnType<typeof useChangeTime> & {
  container: RefObject<HTMLDivElement | null>;
  plotly: PlotlyModule | null;
  input: FigureProps;
  timing: string | undefined;
  setFailed: (failed: boolean) => void;
}) => {
  const [frameDraw] = useState(createFrameDraw);
  // The colours are read when drawing, so a change of theme draws again.
  const dark = useDarkTheme();

  useEffect(() => {
    const element = container.current;

    if (plotly === null || element === null) {
      return;
    }
    const draw = () => {
      drawFigure({
        element,
        plotly,
        input,
        timing,
        change: { changedAt, painted },
        setFailed,
      });
    };
    frameDraw.request(draw);
    // Printing turns the page light (`followTheme`, set up first, so it runs first); a frame would
    // come after the page is printed, so the chart is drawn again at once.
    const drawForPrint = () => {
      frameDraw.cancel();
      draw();
    };
    window.addEventListener("beforeprint", drawForPrint);

    return () => {
      window.removeEventListener("beforeprint", drawForPrint);
    };
    // The refs and the state setter never change, so they draw nothing again.
  }, [
    frameDraw,
    plotly,
    input,
    timing,
    container,
    changedAt,
    painted,
    setFailed,
    dark,
  ]);

  useEffect(() => {
    const element = container.current;

    if (plotly === null || element === null) {
      return;
    }

    return () => {
      frameDraw.cancel();
      plotly.purge(element);
    };
  }, [frameDraw, plotly, container]);
};

const Plot = ({
  description,
  failedText,
  timing,
  changedAtMs,
  plotRef,
  ...figure
}: FigureProps & {
  description: string;
  failedText: string;
  timing?: string | undefined;
  changedAtMs?: number | null | undefined;
  plotRef: RefObject<HTMLDivElement | null>;
}) => {
  const container = plotRef;
  const { changedAt, painted } = useChangeTime(changedAtMs);
  const { plotly, failed, setFailed } = useLoadedPlotly();
  const input = useFigureInput(figure);
  useDrawing({
    container,
    plotly,
    input,
    timing,
    changedAt,
    painted,
    setFailed,
  });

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
};

const legendReferences = (
  lines: readonly ReferenceLine[],
): readonly ReferenceLine[] =>
  lines.filter((line) => line.curve !== undefined && line.inLegend === true);

const chartDescription = (
  { description, beyondFitRange, curves }: TransportChartProps,
  fitRange: ChartFitRange | null,
): string =>
  beyondFitRange !== undefined && hasCurveBeyond(curves, fitRange)
    ? `${description}. ${beyondFitRange.description}`
    : description;

const ChartFigure = (
  props: Omit<TransportChartProps, "empty" | "plotRef"> & {
    plotRef: RefObject<HTMLDivElement | null>;
  },
) => {
  const {
    curves,
    measurements = null,
    interpolated = null,
    fitRange = null,
    referenceLines = NO_REFERENCE_LINES,
  } = props;

  return (
    <figure className="m-0 flex flex-col gap-2">
      <Legend
        curves={curves}
        outdated={props.outdated === true}
        references={legendReferences(referenceLines)}
        measurementsLabel={measurements?.label ?? null}
        interpolatedLabel={interpolated?.label ?? null}
      />
      <Plot
        curves={curves}
        measurements={measurements}
        interpolated={interpolated}
        fitRange={fitRange}
        referenceLines={referenceLines}
        xAxisTitle={props.xAxisTitle}
        xAxisScale={props.xAxisScale}
        xAxisSpan={props.xAxisSpan}
        xAxisLog={props.xAxisLog}
        yAxisTitle={props.yAxisTitle}
        yLimit={props.yLimit}
        yAxisLog={props.yAxisLog}
        outdated={props.outdated}
        description={chartDescription(props, fitRange)}
        failedText={props.failedText}
        outsideRangeLabel={props.beyondFitRange?.label}
        timing={props.timing}
        changedAtMs={props.changedAtMs}
        plotRef={props.plotRef}
      />
    </figure>
  );
};

const TransportChartView = ({
  empty = null,
  plotRef: givenRef,
  ...props
}: TransportChartProps) => {
  const ownRef = useRef<HTMLDivElement>(null);
  const plotRef = givenRef ?? ownRef;

  if (empty !== null) {
    return <ChartEmptyState title={empty.title} text={empty.text} />;
  }

  return <ChartFigure {...props} plotRef={plotRef} />;
};

/** Renders again only for new props, as a glide's frame or a step gives some charts nothing new. */
export const TransportChart = memo(TransportChartView);
