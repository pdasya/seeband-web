import { useEffect, useState } from "react";
import { useShallow } from "zustand/react/shallow";

import { loadedAs, MEASUREMENT_STRINGS } from "@entities/measurement";
import {
  type ChartTab,
  type DerivedKind,
  ENERGY_IN_K,
  hasFittedValues,
  type LiveCalc,
  rmseIssueText,
  useModels,
  useSessionStore,
} from "@entities/session";
import { coreVersionLines } from "@features/export";
import { runLines } from "@features/export";
import { apiClient, QUANTITIES, type Schema, unwrap } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { plainSubscripts, Subscripted } from "@shared/lib/subscripts";
import { APP_VERSION, withCommit } from "@shared/lib/version";

import { RESULTS_STRINGS } from "../config/strings";
import {
  ADDITIONAL,
  curveCoreVersions as curveCoreVersionsOf,
  type ReportChart,
  reportChart,
  reportReady,
} from "../model/report-chart";

const { report: text } = RESULTS_STRINGS;
const { data: dataText } = MEASUREMENT_STRINGS;

/** Prints once the pictures are on the page, and drops them after. */
const usePrintCycle = (
  printing: number,
  setCharts: (charts: readonly ReportChart[] | null) => void,
) => {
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
  }, [setCharts]);
};

const serverVersions = async () => {
  const server = await unwrap(apiClient.GET("/api/health")).catch(() => null);

  return {
    api: server === null ? null : withCommit(server.version, server.commit),
    core: server?.core_version ?? null,
  };
};

export const useReport = ({
  mode,
  measured,
  derived,
}: {
  mode: Schema<"FitModeResponse"> | undefined;
  measured: LiveCalc;
  derived: Record<DerivedKind, LiveCalc>;
}) => {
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

  usePrintCycle(printing, setCharts);

  const prepare = async () => {
    if (mode === undefined) {
      return;
    }
    setPreparing(true);
    setFailed(false);
    try {
      const session = useSessionStore.getState();
      const tabs = [...(mode.quantities as readonly ChartTab[]), ...ADDITIONAL];
      const made = await Promise.all(
        tabs.map((tab) =>
          reportChart({ tab, mode, energy, measured, derived, session }),
        ),
      );
      setCharts(made);
      const versions = await serverVersions();
      setApiVersion(versions.api);
      setServerCoreVersion(versions.core);
      setCurveCoreVersions(curveCoreVersionsOf(measured, derived));
      setPrinting((count) => count + 1);
    } catch {
      setFailed(true);
    } finally {
      setPreparing(false);
    }
  };

  return {
    charts,
    apiVersion,
    serverCoreVersion,
    curveCoreVersions,
    preparing,
    failed,
    ready: reportReady({ mode, measured, derived }),
    prepare,
  };
};

type Session = Parameters<typeof runLines>[0];

const runReportLines = (
  session: Session,
  mode: Schema<"FitModeResponse"> | undefined,
  curve: Schema<"CalcResponse"> | null | undefined,
): string[] =>
  mode === undefined
    ? []
    : [
        ...runLines(
          session,
          mode,
          curve?.rmse ?? null,
          hasFittedValues(session.fit),
        ),
        ...mode.quantities.flatMap((quantity) => {
          const issue = rmseIssueText(curve, quantity);

          return issue === null ? [] : [issue];
        }),
      ];

const DataList = ({ data }: { data: Session["data"] }) => (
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
            text={text.file({
              symbol:
                SHARED_STRINGS.data.quantities[loadedAs(quantity, entry)]
                  .symbol,
              name: source.kind === "file" ? source.name : dataText.demoSource,
              points: measurement.points,
              minK: measurement.min_temperature_k,
              maxK: measurement.max_temperature_k,
            })}
          />
        </li>,
      ];
    })}
  </ul>
);

const RunList = ({ run }: { run: readonly string[] }) => (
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
);

export const ReportHeader = ({
  apiVersion,
  serverCoreVersion,
  curveCoreVersions,
  mode,
  curve,
}: {
  apiVersion: string | null;
  serverCoreVersion?: string | null;
  curveCoreVersions?: readonly (string | undefined)[];
  mode?: Schema<"FitModeResponse"> | undefined;
  curve?: Schema<"CalcResponse"> | null;
}) => {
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
  const run = runReportLines(session, mode, curve);

  return (
    <div className="hidden print:block">
      {/* Not a heading, as the page's own h1 follows. */}
      <p className="m-0 text-xl font-semibold">{text.title}</p>
      <p className="m-0 mt-1 text-xs text-muted-foreground">
        {text.made(new Date().toLocaleString("en-GB"), APP_VERSION, apiVersion)}
      </p>
      {coreVersionLines(serverCoreVersion, session.fit, curveCoreVersions).map(
        (line) => (
          <p key={line} className="m-0 text-xs text-muted-foreground">
            <Subscripted text={line} />
          </p>
        ),
      )}
      <h2 className="m-0 mt-3 text-sm font-semibold">{text.data}</h2>
      <DataList data={session.data} />
      {run.length > 0 && <RunList run={run} />}
    </div>
  );
};

const MissingChart = ({ chart }: { chart: ReportChart }) => (
  <p className="m-0 text-xs">
    <span className="font-medium">
      <Subscripted text={chart.title} />
    </span>
    {": "}
    <span className="text-muted-foreground">
      <Subscripted text={chart.missing} />
    </span>
  </p>
);

const DrawnChart = ({ chart, src }: { chart: ReportChart; src: string }) => (
  <figure className="m-0 break-inside-avoid">
    <figcaption className="text-xs">
      <span className="font-medium">
        <Subscripted text={chart.title} />
      </span>
      <span className="block text-[10px] text-muted-foreground">
        <Subscripted text={chart.legend} />
      </span>
    </figcaption>
    <img
      src={src}
      alt={plainSubscripts(text.chartAlt(chart.title))}
      className="w-full"
    />
    {chart.note !== null && (
      <p className="m-0 text-[10px] text-muted-foreground">
        <Subscripted text={chart.note} />
      </p>
    )}
  </figure>
);

export const ReportCharts = ({
  charts,
}: {
  charts: readonly ReportChart[] | null;
}) => {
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
            <MissingChart key={chart.tab} chart={chart} />
          ) : (
            <DrawnChart key={chart.tab} chart={chart} src={chart.src} />
          ),
        )}
      </div>
    </section>
  );
};
