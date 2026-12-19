import { useState } from "react";
import { limitedRanges } from "@/model/interpolatedRanges";

import {
  apiClient,
  type CalcRequest,
  type CalcResponse,
  type DopingSweepResponse,
} from "@/api/client";
import { ApiError } from "@/api/errors";
import { APP_VERSION, withCommit } from "@/lib/version";
import { useModels } from "@/api/queries";
import { strToU8, zipSync } from "fflate";

import {
  CHART_ONLY_KINDS,
  chartTabView,
  DERIVED_KINDS_ASKED,
  ENERGY_IN_K,
  kindTakesScattering,
  SWEEP_TABS,
  type DerivedKind,
} from "@/model/chartTabs";
import { chartCsv, hasNumbers } from "@/model/chartData";
import {
  csvFile,
  dataFile,
  derivedColumns,
  derivedRows,
  exportHeader,
  exportShortHeader,
  graphFile,
  modeLabel,
  parametersCsv,
  parametersFile,
  shortCsvFile,
  shortDataFile,
  zipEntries,
  type ParametersOfFile,
} from "@/model/exportFiles";
import {
  calcRequest,
  derivedRequest,
  dopingSweepRequest,
} from "@/model/liveCurves";
import { retriesByItself } from "@/model/latestOnly";
import {
  interpolationLines,
  recordedHolds,
  rmseLines,
  runLines,
} from "@/model/runRecord";
import { fitRequest } from "@/model/fitRequest";
import { sessionFile } from "@/session/sessionFile";
import { hasFittedValues, resultIssues } from "@/model/resultSummary";
import { defaultHeld, fitModeOf } from "@/model/selection";
import {
  loadedAs,
  QUANTITIES,
  type ChartTab,
  useSessionStore,
  type SessionState,
} from "@/session/store";
import { STRINGS } from "@/strings";

const { export: text, chart: chartText } = STRINGS;

/** The charts a ZIP saves as drawn: with measured points, or against their own x axis. */
const DRAWN_TABS: readonly ChartTab[] = [
  "power_factor",
  "hall_mobility",
  "weighted_mobility",
  ...SWEEP_TABS,
];

// Long enough for a browser to take the file before its address is freed.
const RELEASE_AFTER_MS = 60_000;

/** Temporary admission failures can outlive a live curve; an export must still finish or fail. */
function exportCalc(request: CalcRequest): Promise<CalcResponse> {
  return retried(() => apiClient.postCalc(request));
}

async function retried<T>(ask: () => Promise<T>): Promise<T> {
  for (let attempt = 0; ; attempt += 1) {
    try {
      return await ask();
    } catch (error) {
      if (
        attempt >= 2 ||
        !(error instanceof ApiError) ||
        !retriesByItself(error)
      ) {
        throw error;
      }
      await new Promise((resolve) =>
        setTimeout(resolve, (error.retryAfterS ?? 0) * 1000),
      );
    }
  }
}

/** Hands the user a file, as a download. */
export function download(
  name: string,
  contents: string | Uint8Array<ArrayBuffer>,
  type = "text/plain;charset=utf-8",
): void {
  const url = URL.createObjectURL(new Blob([contents], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.hidden = true;
  // In the page, and freed later, as Firefox and Safari can drop a download otherwise.
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => {
    URL.revokeObjectURL(url);
  }, RELEASE_AFTER_MS);
}

async function serverVersions() {
  try {
    return await apiClient.getHealth();
  } catch {
    return null;
  }
}

/** Whether interpolated values are those the curves were sent, as the session treats them. */
function inUse(interpolation: SessionState["interpolation"]): boolean {
  return interpolation.enabled && !interpolation.loading;
}

/**
 * The values a fit started from, so that the curve before it can be drawn again: also while it
 * runs, or after it failed, as each iteration writes its values on screen. A change of values ends
 * a fit's state, so with none the values on screen are those before any fit.
 */
function preFitState(state: SessionState, modeId: string): SessionState {
  const start = state.fitStartValues;
  return state.fit.status !== "idle" && start !== null
    ? { ...state, parameters: { ...state.parameters, [modeId]: start } }
    : state;
}

/**
 * The exports of the fit and results screens. Each reads the session when pressed, and asks the
 * server for the curves it needs, as the client calculates nothing.
 */
export function useExport() {
  const { data: models } = useModels();
  const energy = models?.energy_display ?? ENERGY_IN_K;
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);

  /** The session and its mode as they are now, read once for all of a file. */
  const snapshot = () => {
    const state = useSessionStore.getState();
    const model = models?.models.find(({ id }) => id === state.selection.model);
    const mode = fitModeOf(model, state.selection.fitMode);
    return model === undefined || mode === undefined
      ? null
      : { state, model, mode };
  };

  // From the snapshot the curves were asked for, so that a fit ending or a value changing while
  // the server answers cannot make the header describe another state than the curves.
  const context = async (
    { state, model, mode }: NonNullable<ReturnType<typeof snapshot>>,
    extraIssues: {
      measured?: readonly string[];
      derived?: readonly string[];
      coreVersions?: readonly (string | undefined)[];
      /**
       * The curve whose RMSE the file names: the fitted one, or that of the values in use, or
       * "failed" if asking for it failed.
       */
      curve?: CalcResponse | "failed" | null;
    } = {},
  ) => {
    const issues = resultIssues(mode, {
      fit: state.fit.status === "done" ? state.fit.result.known_issues : [],
      measured: extraIssues.measured ?? [],
      derived: extraIssues.derived ?? [],
    });
    const server = await serverVersions();
    const info = {
      appVersion: APP_VERSION,
      apiVersion:
        server === null ? null : withCommit(server.version, server.commit),
      serverCoreVersion: server?.core_version ?? null,
      curveCoreVersions: extraIssues.coreVersions ?? [],
      date: new Date().toISOString(),
      modelId: model.id,
      modeLabel: modeLabel(mode),
      selection: state.selection,
      degeneracy: mode.degeneracy !== null && mode.degeneracy !== undefined,
      fit: state.fit,
      demo: QUANTITIES.some(
        (quantity) => state.data[quantity]?.source.kind === "demo",
      ),
      issues,
      limitedRanges: limitedRanges(state.interpolation, mode.quantities),
      fromConductivity:
        mode.quantities.includes("resistivity") &&
        loadedAs("resistivity", state.data.resistivity) === "conductivity",
      run: runLines(
        state,
        mode,
        extraIssues.curve === "failed"
          ? "failed"
          : (extraIssues.curve?.rmse ?? null),
        hasFittedValues(state.fit),
      ),
      interpolation: interpolationLines(state, mode),
      rmse: rmseLines(
        extraIssues.curve === "failed"
          ? "failed"
          : (extraIssues.curve?.rmse ?? null),
        hasFittedValues(state.fit),
      ),
    };
    return {
      state,
      mode,
      header: exportHeader(info),
      shortHeader: exportShortHeader(info),
    };
  };

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setFailed(false);
    try {
      await work();
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };

  /** The session as the text of a session file. */
  const sessionText = async (state: SessionState) => {
    const server = await serverVersions();
    const file = await sessionFile(
      state,
      {
        appVersion: APP_VERSION,
        apiVersion:
          server === null ? null : withCommit(server.version, server.commit),
        saved: new Date().toISOString(),
      },
      (inputs) => {
        const built = fitRequest(inputs, models?.models);
        return "request" in built ? built.request : null;
      },
    );
    return `${JSON.stringify(file, null, 1)}\n`;
  };

  const calc = async (state: SessionState): Promise<CalcResponse | null> => {
    const request = calcRequest(state, models?.models);
    return request === null ? null : exportCalc(request);
  };

  /**
   * The curves of a file: `short` only that of the values in use, `full` also the curve before the
   * fit and each other kind the mode offers over T, and `zip` as `full` with the charts saved as
   * drawn (power factor, mobilities, Pisarenko and Jonker). With the header that names their flags.
   */
  const everything = async (scope: "short" | "full" | "zip") => {
    const now = snapshot();
    if (now === null) {
      return null;
    }
    const { state, mode } = now;
    const fitted = hasFittedValues(state.fit);
    const kinds =
      scope === "short"
        ? []
        : DERIVED_KINDS_ASKED.filter(
            (kind) =>
              kindTakesScattering(kind, state.selection.scattering) &&
              mode.curves.some(
                (curve) => curve.kind === kind && curve.available,
              ),
          );
    // Results also asks for live curves. Keep the export to one slot rather than submitting
    // every graph at once and exceeding the API's per-client calculation admission limit.
    // With no fit, the curve before it is that of the values in use.
    const preFit =
      scope === "short" && state.fit.status !== "idle"
        ? null
        : await calc(preFitState(state, mode.id));
    const fit = fitted ? await calc(state) : null;
    // After a failed fit the values in use are its last iteration's, which neither curve is of,
    // so they get their own.
    const inUse: CalcResponse | "failed" | null = fitted
      ? fit
      : state.fit.status === "idle"
        ? preFit
        : await calc(state).catch(() => "failed" as const);
    const graphs: { kind: DerivedKind; result: CalcResponse }[] = [];
    // A chart-only kind is an extra, which the file goes without, and names, if it fails.
    const failedKinds: DerivedKind[] = [];
    for (const kind of kinds) {
      const request = derivedRequest(state, models?.models, kind);
      if (request === null) continue;
      if (CHART_ONLY_KINDS.includes(kind)) {
        const result = await exportCalc(request).catch(() => null);
        if (result === null) failedKinds.push(kind);
        else graphs.push({ kind, result });
      } else {
        graphs.push({ kind, result: await exportCalc(request) });
      }
    }
    const sweepRequest =
      scope === "zip"
        ? dopingSweepRequest(state, models?.models, state.sweepTemperatureK)
        : null;
    // Pisarenko and Jonker are extras of the ZIP, which goes without them, and says so, if their
    // sweep cannot be made.
    const sweep: DopingSweepResponse | "failed" | null =
      sweepRequest === null
        ? null
        : await retried(() => apiClient.postDopingSweep(sweepRequest)).catch(
            () => "failed" as const,
          );
    // Chart-only kinds go as drawn charts, so a missing one is named among those.
    const missing = kinds.filter(
      (kind) =>
        !CHART_ONLY_KINDS.includes(kind) &&
        !graphs.some((graph) => graph.kind === kind),
    );
    const made = await context(now, {
      measured: [...(preFit?.known_issues ?? []), ...(fit?.known_issues ?? [])],
      derived: graphs.flatMap(({ result }) => result.known_issues),
      coreVersions: [
        preFit,
        fit,
        ...graphs.map(({ result }) => result),
        sweep === "failed" ? null : sweep,
      ]
        .filter(
          (result): result is CalcResponse | DopingSweepResponse =>
            result !== null,
        )
        .map((result) => result.core_version),
      curve: inUse,
    });
    const parameters: ParametersOfFile = {
      selection: state.selection,
      saved: state.parameters[mode.id],
      fit: state.fit,
      held: recordedHolds(state, mode.id, defaultHeld(mode)),
    };
    const current = inUse === "failed" ? null : inUse;
    // Charts against their own x axis, or with measured points, as their Save as data has them.
    const drawnTabs = scope === "zip" ? DRAWN_TABS : [];
    const drawn: Record<string, string> = {};
    const notDrawn: { tab: string; failed: boolean }[] = [];
    for (const tab of drawnTabs) {
      if (
        (sweep === "failed" && SWEEP_TABS.includes(tab)) ||
        failedKinds.some((kind) => kind === tab)
      ) {
        notDrawn.push({ tab, failed: true });
        continue;
      }
      const view = chartTabView(
        tab,
        mode,
        {
          data: state.data,
          interpolation: state.interpolation,
          energy,
          fitRange:
            state.selection.minTemperatureK === null ||
            state.selection.maxTemperatureK === null
              ? null
              : {
                  minK: state.selection.minTemperatureK,
                  maxK: state.selection.maxTemperatureK,
                },
          scattering: state.selection.scattering,
          sweepTemperatureK: state.sweepTemperatureK,
        },
        current,
        graphs.find(({ kind }) => kind === tab)?.result ?? null,
        null,
        sweep === "failed" ? null : sweep,
      );
      if (view.empty === null && hasNumbers(view)) {
        drawn[tab] = chartCsv(
          view,
          view.xAxis?.title ?? chartText.temperatureAxis,
          made.header,
        );
      } else {
        notDrawn.push({ tab, failed: false });
      }
    }
    return {
      ...made,
      preFit,
      fit,
      graphs: graphs.filter(({ kind }) => !CHART_ONLY_KINDS.includes(kind)),
      allGraphs: graphs,
      missing,
      notDrawn,
      drawn,
      parameters,
      current: { result: current, fitted },
    };
  };

  const parametersAs = (
    build: typeof parametersFile,
    name: string,
    full: boolean,
    type?: string,
  ) =>
    run(async () => {
      const now = snapshot();
      if (now !== null) {
        // For the RMSE of the values in the file; a file without it still goes.
        const curve = await calc(now.state).catch(() => "failed" as const);
        const { state, mode, header, shortHeader } = await context(now, {
          curve,
        });
        download(
          name,
          build(
            full ? header : shortHeader,
            mode,
            state.selection,
            state.parameters[mode.id],
            state.fit,
            recordedHolds(state, mode.id, defaultHeld(mode)),
          ),
          type,
        );
      }
    });

  return {
    busy,
    failed,
    /**
     * By default the parameters, the measured data and the curve of the values in use; with `full`
     * also the interpolated values, the curve before the fit and every other curve over T.
     */
    data: (full: boolean) =>
      run(async () => {
        const made = await everything(full ? "full" : "short");
        if (made !== null) {
          const { mode, state } = made;
          download(
            text.dataFile,
            full
              ? dataFile(
                  made.header,
                  mode,
                  state,
                  made.preFit,
                  made.fit,
                  derivedColumns(
                    made.allGraphs,
                    (made.preFit ?? made.current.result)?.measured_points,
                    energy,
                    inUse(state.interpolation),
                  ),
                )
              : shortDataFile(
                  made.shortHeader,
                  mode,
                  state,
                  made.current,
                  made.parameters,
                ),
          );
        }
      }),
    /** The same points, as one table with a row each. */
    csv: (full: boolean) =>
      run(async () => {
        const made = await everything(full ? "full" : "short");
        if (made !== null) {
          const { mode, state } = made;
          download(
            text.csvFile,
            full
              ? csvFile(
                  made.header,
                  mode,
                  state,
                  made.preFit,
                  made.fit,
                  derivedRows(
                    made.allGraphs,
                    (made.preFit ?? made.current.result)?.measured_points,
                    made.current.fitted,
                  ),
                )
              : shortCsvFile(
                  made.shortHeader,
                  mode,
                  state,
                  made.current,
                  made.parameters,
                ),
            "text/csv;charset=utf-8",
          );
        }
      }),
    /** A file for each part, in one ZIP, with every graph: always the full summary. */
    zip: () =>
      run(async () => {
        const made = await everything("zip");
        if (made !== null) {
          const { header, mode, state, preFit, fit, graphs, missing } = made;
          // The session is an extra of the ZIP, which goes without it if it cannot be made.
          const session = await sessionText(state).catch(() => null);
          const entries = zipEntries(
            header,
            mode,
            state,
            preFit,
            fit,
            parametersFile(
              header,
              mode,
              state.selection,
              state.parameters[mode.id],
              state.fit,
              recordedHolds(state, mode.id, defaultHeld(mode)),
            ),
            graphs,
            energy,
            missing,
            { files: made.drawn, absent: made.notDrawn },
          );
          download(
            text.zipFile,
            zipSync(
              Object.fromEntries(
                Object.entries({
                  ...entries,
                  ...(session === null ? {} : { [text.sessionFile]: session }),
                }).map(([name, contents]) => [name, strToU8(contents)]),
              ),
            ) as Uint8Array<ArrayBuffer>,
            "application/zip",
          );
        }
      }),
    /** The values in use, with how each was found, as text: `full` with the whole header. */
    parameters: (full: boolean) =>
      parametersAs(parametersFile, text.parametersFile, full),
    /** The same, as a CSV. */
    parametersCsv: (full: boolean) =>
      parametersAs(
        parametersCsv,
        text.parametersCsvFile,
        full,
        "text/csv;charset=utf-8",
      ),
    /** The session, to load back later: data, settings and the last fit, kept by the user only. */
    session: () =>
      run(async () => {
        const now = snapshot();
        download(
          text.sessionFile,
          await sessionText(now?.state ?? useSessionStore.getState()),
          "application/json;charset=utf-8",
        );
      }),
    /** One additional graph, from the answers it already drew. */
    graph: (
      name: string,
      temperatureK: readonly number[],
      curves: readonly { name: string; values: readonly (number | null)[] }[],
      issues: readonly string[],
      coreVersion?: string,
    ) =>
      run(async () => {
        const now = snapshot();
        if (now !== null) {
          const { header } = await context(now, {
            derived: issues,
            coreVersions: [coreVersion],
          });
          download(
            text.graphFile(name),
            graphFile(header, temperatureK, curves, energy),
          );
        }
      }),
    /**
     * One graph as it is drawn, against its own x axis, under the same header as the others:
     * `file` is its name, and `contents` makes it from that header.
     */
    drawn: (
      file: string,
      contents: (header: readonly string[]) => string,
      issues: readonly string[],
      coreVersion?: string,
    ) =>
      run(async () => {
        const now = snapshot();
        if (now !== null) {
          const { header } = await context(now, {
            derived: issues,
            coreVersions: [coreVersion],
          });
          download(file, contents(header), "text/csv;charset=utf-8");
        }
      }),
  };
}
