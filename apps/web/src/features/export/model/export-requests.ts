import { fitModeOf } from "@entities/fit-model";
import { limitedRanges, loadedAs } from "@entities/measurement";
import {
  calcRequest,
  CHART_ONLY_KINDS,
  DERIVED_KINDS_ASKED,
  type DerivedKind,
  derivedRequest,
  dopingSweepRequest,
  fitRequest,
  hasFittedValues,
  kindTakesScattering,
  modeLabel,
  resultIssues,
  sessionFile,
  type SessionState,
  useSessionStore,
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

import { exportHeader, exportShortHeader } from "../lib/export-files";
import { interpolationLines, rmseLines, runLines } from "../lib/run-record";

export type Models = readonly Schema<"ModelResponse">[] | undefined;
export type Curve = Schema<"CalcResponse"> | "failed" | null;
export type Sweep = Schema<"DopingSweepResponse"> | "failed" | null;
export interface Graph {
  kind: DerivedKind;
  result: Schema<"CalcResponse">;
}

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

/** Temporary admission failures can outlive a live curve; an export must still finish or fail. */
const exportCalc = (
  request: Schema<"CalcRequest">,
): Promise<Schema<"CalcResponse">> =>
  retried(() => unwrap(apiClient.POST("/api/calc", { body: request })));

const serverVersions = async () => {
  try {
    return await unwrap(apiClient.GET("/api/health"));
  } catch {
    return null;
  }
};

const apiVersionOf = (
  server: Awaited<ReturnType<typeof serverVersions>>,
): string | null =>
  server === null ? null : withCommit(server.version, server.commit);

/** Also while a fit runs or after it failed, as each iteration overwrites the values on screen. */
export const preFitState = (
  state: SessionState,
  modeId: string,
): SessionState => {
  const start = state.fitStartValues;

  return state.fit.status !== "idle" && start !== null
    ? { ...state, parameters: { ...state.parameters, [modeId]: start } }
    : state;
};

export const snapshotOf = (models: Models) => {
  const state = useSessionStore.getState();
  const model = models?.find(({ id }) => id === state.selection.model);
  const mode = fitModeOf(model, state.selection.fitMode);

  return model === undefined || mode === undefined
    ? null
    : { state, model, mode };
};

export type Snapshot = NonNullable<ReturnType<typeof snapshotOf>>;

export interface ExtraIssues {
  measured?: readonly string[];
  derived?: readonly string[];
  coreVersions?: readonly (string | undefined)[];
  curve?: Curve;
}

const curveRmse = (curve: Curve | undefined) =>
  curve === "failed" ? "failed" : (curve?.rmse ?? null);

const headerInfo = ({
  snapshot: { state, model, mode },
  extraIssues,
  apiVersion,
  serverCoreVersion,
}: {
  snapshot: Snapshot;
  extraIssues: ExtraIssues;
  apiVersion: string | null;
  serverCoreVersion: string | null;
}) => ({
  appVersion: APP_VERSION,
  apiVersion,
  serverCoreVersion,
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
  issues: resultIssues(mode, {
    fit: state.fit.status === "done" ? state.fit.result.known_issues : [],
    measured: extraIssues.measured ?? [],
    derived: extraIssues.derived ?? [],
  }),
  limitedRanges: limitedRanges(state.interpolation, mode.quantities),
  fromConductivity:
    mode.quantities.includes("resistivity") &&
    loadedAs("resistivity", state.data.resistivity) === "conductivity",
  run: runLines(
    state,
    mode,
    curveRmse(extraIssues.curve),
    hasFittedValues(state.fit),
  ),
  interpolation: interpolationLines(state, mode),
  rmse: rmseLines(curveRmse(extraIssues.curve), hasFittedValues(state.fit)),
});

/**
 * From the snapshot the curves were asked for, so that a fit ending or a value changing while the
 * server answers cannot make the header describe another state than the curves.
 */
export const exportContext = async (
  snapshot: Snapshot,
  extraIssues: ExtraIssues = {},
) => {
  const server = await serverVersions();
  const info = headerInfo({
    snapshot,
    extraIssues,
    apiVersion: apiVersionOf(server),
    serverCoreVersion: server?.core_version ?? null,
  });

  return {
    state: snapshot.state,
    mode: snapshot.mode,
    header: exportHeader(info),
    shortHeader: exportShortHeader(info),
  };
};

export const sessionText = async (
  state: SessionState,
  models: Models,
): Promise<string> => {
  const server = await serverVersions();
  const file = await sessionFile(
    state,
    {
      appVersion: APP_VERSION,
      apiVersion: apiVersionOf(server),
      saved: new Date().toISOString(),
    },
    (inputs) => {
      const built = fitRequest(inputs, models);

      return "request" in built ? built.request : null;
    },
  );

  return `${JSON.stringify(file, null, 1)}\n`;
};

export const calcOf = async (
  state: SessionState,
  models: Models,
): Promise<Schema<"CalcResponse"> | null> => {
  const request = calcRequest(state, models);

  return request === null ? null : exportCalc(request);
};

export const askedKinds = (
  scope: "short" | "full" | "zip",
  { state, mode }: Snapshot,
): DerivedKind[] =>
  scope === "short"
    ? []
    : DERIVED_KINDS_ASKED.filter(
        (kind) =>
          kindTakesScattering(kind, state.selection.scattering) &&
          mode.curves.some((curve) => curve.kind === kind && curve.available),
      );

/** A graph only drawn may fail alone; one written to a file fails the export. */
export const derivedGraphs = async (
  state: SessionState,
  models: Models,
  kinds: readonly DerivedKind[],
): Promise<{ graphs: Graph[]; failedKinds: DerivedKind[] }> => {
  const graphs: Graph[] = [];
  const failedKinds: DerivedKind[] = [];
  for (const kind of kinds) {
    const request = derivedRequest(state, models, kind);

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

  return { graphs, failedKinds };
};

export const dopingSweep = async (
  scope: "short" | "full" | "zip",
  state: SessionState,
  models: Models,
): Promise<Sweep> => {
  const sweepRequest =
    scope === "zip"
      ? dopingSweepRequest(state, models, state.sweepTemperatureK)
      : null;

  return sweepRequest === null
    ? null
    : await retried(() =>
        unwrap(apiClient.POST("/api/doping-sweep", { body: sweepRequest })),
      ).catch(() => "failed" as const);
};

export const coreVersionsOf = (
  results: readonly (
    Schema<"CalcResponse"> | Schema<"DopingSweepResponse"> | null
  )[],
): (string | undefined)[] =>
  results
    .filter(
      (
        result,
      ): result is Schema<"CalcResponse"> | Schema<"DopingSweepResponse"> =>
        result !== null,
    )
    .map((result) => result.core_version);
