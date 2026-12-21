import { strToU8, zipSync } from "fflate";
import { useState } from "react";

import { defaultHeld, fitModeOf } from "@entities/fit-model";
import { limitedRanges, loadedAs } from "@entities/measurement";
import {
  calcRequest,
  CHART_ONLY_KINDS,
  chartCsv,
  type ChartTab,
  chartTabView,
  csvFile,
  dataFile,
  DERIVED_KINDS_ASKED,
  derivedColumns,
  type DerivedKind,
  derivedRequest,
  derivedRows,
  dopingSweepRequest,
  ENERGY_IN_K,
  exportHeader,
  exportShortHeader,
  fitRequest,
  graphFile,
  hasFittedValues,
  hasNumbers,
  interpolationLines,
  kindTakesScattering,
  modeLabel,
  parametersCsv,
  parametersFile,
  type ParametersOfFile,
  recordedHolds,
  resultIssues,
  rmseLines,
  runLines,
  SESSION_STRINGS,
  sessionFile,
  type SessionState,
  shortCsvFile,
  shortDataFile,
  SWEEP_TABS,
  useModels,
  useSessionStore,
  zipEntries,
} from "@entities/session";
import {
  apiClient,
  ApiError,
  QUANTITIES,
  type Schema,
  unwrap,
} from "@shared/api";
import { retriesByItself } from "@shared/lib/latest-only";
import { APP_VERSION, withCommit } from "@shared/lib/version";

const { export: text, chart: chartText } = SESSION_STRINGS;

const DRAWN_TABS: readonly ChartTab[] = [
  "power_factor",
  "hall_mobility",
  "weighted_mobility",
  ...SWEEP_TABS,
];

// Long enough for a browser to take the file before its address is freed.
const RELEASE_AFTER_MS = 60_000;

/** Temporary admission failures can outlive a live curve; an export must still finish or fail. */
const exportCalc = (
  request: Schema<"CalcRequest">,
): Promise<Schema<"CalcResponse">> =>
  retried(() => unwrap(apiClient.POST("/api/calc", { body: request })));

const retried = async <T>(ask: () => Promise<T>): Promise<T> => {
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
};

export const download = (
  name: string,
  contents: string | Uint8Array<ArrayBuffer>,
  type = "text/plain;charset=utf-8",
): void => {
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
};

const serverVersions = async () => {
  try {
    return await unwrap(apiClient.GET("/api/health"));
  } catch {
    return null;
  }
};

const inUse = (interpolation: SessionState["interpolation"]): boolean =>
  interpolation.enabled && !interpolation.loading;

/** Also while a fit runs or after it failed, as each iteration overwrites the values on screen. */
const preFitState = (state: SessionState, modeId: string): SessionState => {
  const start = state.fitStartValues;

  return state.fit.status !== "idle" && start !== null
    ? { ...state, parameters: { ...state.parameters, [modeId]: start } }
    : state;
};

/** Asks the server for every curve, as the client calculates nothing. */
export const useExport = () => {
  const { data: models } = useModels();
  const energy = models?.energy_display ?? ENERGY_IN_K;
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);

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
      curve?: Schema<"CalcResponse"> | "failed" | null;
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

  const calc = async (
    state: SessionState,
  ): Promise<Schema<"CalcResponse"> | null> => {
    const request = calcRequest(state, models?.models);

    return request === null ? null : exportCalc(request);
  };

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
    const inUse: Schema<"CalcResponse"> | "failed" | null = fitted
      ? fit
      : state.fit.status === "idle"
        ? preFit
        : await calc(state).catch(() => "failed" as const);
    const graphs: { kind: DerivedKind; result: Schema<"CalcResponse"> }[] = [];
    const failedKinds: DerivedKind[] = [];
    for (const kind of kinds) {
      const request = derivedRequest(state, models?.models, kind);

      if (request === null) {
        continue;
      }

      if (CHART_ONLY_KINDS.includes(kind)) {
        const result = await exportCalc(request).catch(() => null);

        if (result === null) {
          failedKinds.push(kind);
        } else {
          graphs.push({ kind, result });
        }
      } else {
        graphs.push({ kind, result: await exportCalc(request) });
      }
    }
    const sweepRequest =
      scope === "zip"
        ? dopingSweepRequest(state, models?.models, state.sweepTemperatureK)
        : null;
    const sweep: Schema<"DopingSweepResponse"> | "failed" | null =
      sweepRequest === null
        ? null
        : await retried(() =>
            unwrap(apiClient.POST("/api/doping-sweep", { body: sweepRequest })),
          ).catch(() => "failed" as const);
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
          (
            result,
          ): result is Schema<"CalcResponse"> | Schema<"DopingSweepResponse"> =>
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
        const curve = await calc(now.state).catch(() => "failed" as const);
        const { state, mode, header, shortHeader } = await context(now, {
          curve,
        });
        download(
          name,
          build({
            header: full ? header : shortHeader,
            mode,
            selection: state.selection,
            saved: state.parameters[mode.id],
            fit: state.fit,
            held: recordedHolds(state, mode.id, defaultHeld(mode)),
          }),
          type,
        );
      }
    });

  return {
    busy,
    failed,
    data: (full: boolean) =>
      run(async () => {
        const made = await everything(full ? "full" : "short");

        if (made !== null) {
          const { mode, state } = made;
          download(
            text.dataFile,
            full
              ? dataFile({
                  header: made.header,
                  mode,
                  session: state,
                  preFit: made.preFit,
                  fitted: made.fit,
                  extra: derivedColumns(
                    made.allGraphs,
                    (made.preFit ?? made.current.result)?.measured_points,
                    energy,
                    inUse(state.interpolation),
                  ),
                })
              : shortDataFile({
                  header: made.shortHeader,
                  mode,
                  session: state,
                  curve: made.current,
                  parameters: made.parameters,
                }),
          );
        }
      }),
    csv: (full: boolean) =>
      run(async () => {
        const made = await everything(full ? "full" : "short");

        if (made !== null) {
          const { mode, state } = made;
          download(
            text.csvFile,
            full
              ? csvFile({
                  header: made.header,
                  mode,
                  session: state,
                  preFit: made.preFit,
                  fitted: made.fit,
                  extra: derivedRows(
                    made.allGraphs,
                    (made.preFit ?? made.current.result)?.measured_points,
                    made.current.fitted,
                  ),
                })
              : shortCsvFile({
                  header: made.shortHeader,
                  mode,
                  session: state,
                  curve: made.current,
                  parameters: made.parameters,
                }),
            "text/csv;charset=utf-8",
          );
        }
      }),
    zip: () =>
      run(async () => {
        const made = await everything("zip");

        if (made !== null) {
          const { header, mode, state, preFit, fit, graphs, missing } = made;
          const session = await sessionText(state).catch(() => null);
          const entries = zipEntries({
            header,
            mode,
            session: state,
            preFit,
            fitted: fit,
            parameters: parametersFile({
              header,
              mode,
              selection: state.selection,
              saved: state.parameters[mode.id],
              fit: state.fit,
              held: recordedHolds(state, mode.id, defaultHeld(mode)),
            }),
            graphs,
            energy,
            missing,
            drawn: { files: made.drawn, absent: made.notDrawn },
          });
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
    parameters: (full: boolean) =>
      parametersAs(parametersFile, text.parametersFile, full),
    parametersCsv: (full: boolean) =>
      parametersAs(
        parametersCsv,
        text.parametersCsvFile,
        full,
        "text/csv;charset=utf-8",
      ),
    /** Kept by the user only. */
    session: () =>
      run(async () => {
        const now = snapshot();
        download(
          text.sessionFile,
          await sessionText(now?.state ?? useSessionStore.getState()),
          "application/json;charset=utf-8",
        );
      }),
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
};
