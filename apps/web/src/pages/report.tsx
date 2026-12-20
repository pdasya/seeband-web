import { useEffect, useState } from "react";
import { useShallow } from "zustand/react/shallow";

import { apiClient, type CalcResponse } from "@api/client";
import { useModels } from "@api/queries";
import { chartImage } from "@charts/chart-image";
import { hasCurveBeyond } from "@charts/figure";
import { plainSubscripts, Subscripted } from "@lib/subscripts";
import { APP_VERSION, withCommit } from "@lib/version";
import { rmseIssueText } from "@model/calc-issues";
import { beyondFitRange } from "@model/chart-grid";
import {
  bandGapForTab,
  CHART_ONLY_KINDS,
  chartTabView,
  DERIVED_KINDS_ASKED,
  type DerivedKind,
  derivedKind,
  ENERGY_IN_K,
  isQuantityTab,
} from "@model/chart-tabs";
import { coreVersionLines } from "@model/export-files";
import { hasFittedValues } from "@model/result-summary";
import { runLines } from "@model/run-record";
import type { FitModeDescription } from "@model/selection";
import type { LiveCalc } from "@model/use-live-curves";
import {
  type ChartTab,
  loadedAs,
  QUANTITIES,
  useSessionStore,
} from "@session/store";
import { STRINGS } from "@strings";

const { report: text, chart: chartText, data: dataText } = STRINGS;

const ADDITIONAL: readonly ChartTab[] = [
  "chemical_potential",
  "bands",
  "carrier_concentration",
  "lorenz_number",
  "thermal_conductivity",
  "bipolar_thermal_conductivity",
];

export interface ReportChart {
  tab: ChartTab;
  title: string;
  src: string | null;
  /** What each line and set of points is, as a picture has no legend of its own. */
  legend: string;
  note: string | null;
  /** Why the chart is not drawn, as the screen says it, so that paper shows it was not left out. */
  missing: string | null;
}

/** A picture ready to paint, so that print does not take the page before it is. */
async function decoded(src: string): Promise<string> {
  const picture = new Image();
  picture.src = src;
  await picture.decode();

  return src;
}

export function useReport({
  mode,
  measured,
  derived,
}: {
  mode: FitModeDescription | undefined;
  measured: LiveCalc;
  derived: Record<DerivedKind, LiveCalc>;
}) {
  const { data: models } = useModels();
  const energy = models?.energy_display ?? ENERGY_IN_K;
  const [charts, setCharts] = useState<readonly ReportChart[] | null>(null);
  const [apiVersion, setApiVersion] = useState<string | null>(null);
  const [serverCoreVersion, setServerCoreVersion] = useState<string | null>(
    null,
  );
  const [curveCoreVersions, setCurveCoreVersions] = useState<
    readonly (string | undefined)[]
  >([]);
  const [preparing, setPreparing] = useState(false);
  const [failed, setFailed] = useState(false);
  const [printing, setPrinting] = useState(0);

  // Once the pictures are on the page, as print takes the page as it is.
  useEffect(() => {
    if (printing > 0) {
      window.print();
    }
  }, [printing]);

  // After printing, the pictures go: they would be of old values by the next print, and are large.
  useEffect(() => {
    const done = () => {
      setCharts(null);
    };
    window.addEventListener("afterprint", done);

    return () => {
      window.removeEventListener("afterprint", done);
    };
  }, []);

  const prepare = async () => {
    if (mode === undefined) {
      return;
    }
    setPreparing(true);
    setFailed(false);
    try {
      const { data, interpolation, parameters, selection } =
        useSessionStore.getState();
      const { minTemperatureK: minK, maxTemperatureK: maxK } = selection;
      const tabs = [...(mode.quantities as readonly ChartTab[]), ...ADDITIONAL];
      const made = await Promise.all(
        tabs.map(async (tab): Promise<ReportChart> => {
          const kind = derivedKind(tab, mode);
          const view = chartTabView(
            tab,
            mode,
            {
              data,
              interpolation,
              bandGapK: bandGapForTab(tab, mode, parameters),
              energy,
              fitRange: minK === null || maxK === null ? null : { minK, maxK },
            },
            isQuantityTab(tab) || tab === "bands" || tab === "conductivity"
              ? measured.result
              : null,
            kind === null ? null : derived[kind].result,
          );
          const title = chartText.tabs[tab];

          if (view.empty !== null) {
            return {
              tab,
              title,
              src: null,
              legend: "",
              note: null,
              missing: text.notDrawn(view.empty.title, view.empty.text),
            };
          }
          // Every chart of temperature, as its model curve runs beyond the fit range.
          const fitRange =
            view.xAxis === undefined && minK !== null && maxK !== null
              ? { minK, maxK }
              : null;
          const src = await decoded(
            await chartImage({
              curves: view.curves,
              measurements: view.measurements,
              interpolated: view.interpolated,
              fitRange,
              referenceLines: view.referenceLines,
              xAxisTitle: chartText.temperatureAxis,
              yAxisTitle: view.yAxisTitle,
              yAxisLog: view.yAxisLog,
            }),
          );
          // Paper has no hover, so the caption says what the faded line is.
          const beyond = hasCurveBeyond(view.curves, fitRange)
            ? beyondFitRange(fitRange)
            : undefined;
          const legend = [
            text.legend([
              ...(view.measurements === null ? [] : [view.measurements.label]),
              ...(view.interpolated === null || view.interpolated === undefined
                ? []
                : [view.interpolated.label]),
              ...view.curves.map(({ label }) => label),
            ]),
            ...(beyond === undefined ? [] : [beyond.description]),
          ].join(" ");

          return { tab, title, src, legend, note: view.note, missing: null };
        }),
      );
      setCharts(made);
      const server = await apiClient.getHealth().catch(() => null);
      setApiVersion(
        server === null ? null : withCommit(server.version, server.commit),
      );
      setServerCoreVersion(server?.core_version ?? null);
      setCurveCoreVersions(
        [measured.result, ...Object.values(derived).map(({ result }) => result)]
          .filter((result) => result !== null)
          .map((result) => result.core_version),
      );
      setPrinting((count) => count + 1);
    } catch {
      setFailed(true);
    } finally {
      setPreparing(false);
    }
  };

  // Every curve the mode offers is in, as a chart left out for want of one would go unnoticed.
  const ready =
    mode !== undefined &&
    measured.result !== null &&
    measured.stale !== true &&
    DERIVED_KINDS_ASKED.every(
      (kind) =>
        // Results does not draw these, so the report waits for none of them.
        CHART_ONLY_KINDS.includes(kind) ||
        !mode.curves.some((curve) => curve.kind === kind && curve.available) ||
        (derived[kind].result !== null && derived[kind].stale !== true),
    );

  return {
    charts,
    apiVersion,
    serverCoreVersion,
    curveCoreVersions,
    preparing,
    failed,
    ready,
    prepare,
  };
}

export function ReportHeader({
  apiVersion,
  serverCoreVersion,
  curveCoreVersions,
  mode,
  curve,
}: {
  apiVersion: string | null;
  serverCoreVersion?: string | null;
  curveCoreVersions?: readonly (string | undefined)[];
  mode?: FitModeDescription | undefined;
  curve?: CalcResponse | null;
}) {
  const session = useSessionStore(
    useShallow((state) => ({
      data: state.data,
      interpolation: state.interpolation,
      fit: state.fit,
      fitStartValues: state.fitStartValues,
      fitStartNet: state.fitStartNet,
      fitStartNumerical: state.fitStartNumerical,
      selection: state.selection,
      customBounds: state.customBounds,
      held: state.held,
      parameters: state.parameters,
      runs: state.runs,
      restored: state.restored,
    })),
  );
  const { fit, data } = session;
  const run =
    mode === undefined
      ? []
      : [
          ...runLines(session, mode, curve?.rmse ?? null, hasFittedValues(fit)),
          ...mode.quantities.flatMap((quantity) => {
            const issue = rmseIssueText(curve, quantity);

            return issue === null ? [] : [issue];
          }),
        ];

  return (
    <div className="hidden print:block">
      {/* Not a heading, as the page's own h1 follows. */}
      <p className="m-0 text-xl font-semibold">{text.title}</p>
      <p className="m-0 mt-1 text-xs text-muted-foreground">
        {text.made(new Date().toLocaleString("en-GB"), APP_VERSION, apiVersion)}
      </p>
      {coreVersionLines(serverCoreVersion, fit, curveCoreVersions).map(
        (line) => (
          <p key={line} className="m-0 text-xs text-muted-foreground">
            <Subscripted text={line} />
          </p>
        ),
      )}
      <h2 className="m-0 mt-3 text-sm font-semibold">{text.data}</h2>
      <ul className="m-0 mt-1 list-none p-0 text-xs">
        {QUANTITIES.flatMap((quantity) => {
          const entry = data[quantity];

          if (entry === undefined) {
            return [];
          }
          const { measurement, source } = entry;

          return [
            <li key={quantity}>
              <Subscripted
                text={text.file(
                  dataText.quantities[loadedAs(quantity, entry)].symbol,
                  source.kind === "file" ? source.name : dataText.demoSource,
                  measurement.points,
                  measurement.min_temperature_k,
                  measurement.max_temperature_k,
                )}
              />
            </li>,
          ];
        })}
      </ul>
      {run.length > 0 && (
        <>
          <h2 className="m-0 mt-3 text-sm font-semibold">{text.run}</h2>
          <ul className="m-0 mt-1 list-none p-0 text-xs">
            {run.map((line) => (
              <li key={line}>
                <Subscripted text={line} />
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

export function ReportCharts({
  charts,
}: {
  charts: readonly ReportChart[] | null;
}) {
  if (charts === null) {
    return null;
  }

  return (
    <section
      aria-label={text.charts}
      data-report-charts=""
      className="hidden print:block"
    >
      <h2 className="m-0 text-base font-semibold">{text.charts}</h2>
      <div className="mt-2 grid grid-cols-2 gap-3">
        {charts.map((chart) =>
          chart.src === null ? (
            <p key={chart.tab} className="m-0 text-xs">
              <span className="font-medium">
                <Subscripted text={chart.title} />
              </span>
              {": "}
              <span className="text-muted-foreground">
                <Subscripted text={chart.missing} />
              </span>
            </p>
          ) : (
            <figure key={chart.tab} className="m-0 break-inside-avoid">
              <figcaption className="text-xs">
                <span className="font-medium">
                  <Subscripted text={chart.title} />
                </span>
                <span className="block text-[10px] text-muted-foreground">
                  <Subscripted text={chart.legend} />
                </span>
              </figcaption>
              <img
                src={chart.src}
                alt={plainSubscripts(text.chartAlt(chart.title))}
                className="w-full"
              />
              {chart.note !== null && (
                <p className="m-0 text-[10px] text-muted-foreground">
                  <Subscripted text={chart.note} />
                </p>
              )}
            </figure>
          ),
        )}
      </div>
    </section>
  );
}
