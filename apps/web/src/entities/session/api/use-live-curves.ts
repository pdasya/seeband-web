import { useEffect, useMemo, useState } from "react";

import { fitModeOf } from "@entities/fit-model/@x/session";
import { apiClient, type ApiError, type Schema, unwrap } from "@shared/api";
import { createLatestOnly } from "@shared/lib/latest-only";

import {
  type DerivedKind,
  derivedKind,
  drawsMeasuredCurves,
  kindTakesScattering,
  SWEEP_TABS,
} from "../lib/chart-tabs";
import {
  bandDiagramRequest,
  bandDiagramScope,
  calcRequest,
  type CurveSpan,
  derivedRequest,
  dopingSweepRequest,
  dopingSweepScope,
  requestScope,
} from "../lib/live-curves";
import { type SessionState, useSessionStore } from "../model/store";
import { useModels } from "./use-models";

const WIDE: CurveSpan = { wide: true };

// From the change, which includes the debounce. A quick answer shows no indicator, as it would
// only flicker.
const BUSY_AFTER_MS = 600;

export interface LiveCalc<Result = Schema<"CalcResponse">> {
  result: Result | null;
  busy: boolean;
  stale?: boolean;
  error: ApiError | null;
  /** On `performance.now()`'s clock; null for an answer to values already left. */
  changedAtMs?: number | null;
}

export interface LiveCurves {
  measured: LiveCalc;
  derived: Record<DerivedKind, LiveCalc>;
  diagram: LiveCalc<Schema<"BandDiagramResponse">>;
  sweep: LiveCalc<Schema<"DopingSweepResponse">>;
}

interface Answers<Result> {
  result: Result | null;
  resultScope: string | null;
  error: ApiError | null;
  errorScope: string | null;
  settled: string | null;
  changedAtMs: number | null;
}

const NOTHING: Answers<never> = {
  result: null,
  resultScope: null,
  error: null,
  errorScope: null,
  settled: null,
  changedAtMs: null,
};

interface Route<Result> {
  send: (body: string, signal: AbortSignal) => Promise<Result>;
  scopeOf: (body: string) => string;
}

const CALC: Route<Schema<"CalcResponse">> = {
  send: (body, signal) =>
    unwrap(
      apiClient.POST("/api/calc", {
        body: JSON.parse(body) as Schema<"CalcRequest">,
        signal,
      }),
    ),
  scopeOf: (body) => requestScope(JSON.parse(body) as Schema<"CalcRequest">),
};

const BAND_DIAGRAM: Route<Schema<"BandDiagramResponse">> = {
  // openapi-fetch reads the pair `energy_window_k` as an array of any length; the contract says two.
  send: (body, signal) =>
    unwrap(
      apiClient.POST("/api/band-diagram", {
        body: JSON.parse(body) as Schema<"BandDiagramRequest">,
        signal,
      }),
    ) as Promise<Schema<"BandDiagramResponse">>,
  scopeOf: (body) =>
    bandDiagramScope(JSON.parse(body) as Schema<"BandDiagramRequest">),
};

const DOPING_SWEEP: Route<Schema<"DopingSweepResponse">> = {
  send: (body, signal) =>
    unwrap(
      apiClient.POST("/api/doping-sweep", {
        body: JSON.parse(body) as Schema<"DopingSweepRequest">,
        signal,
      }),
    ),
  scopeOf: (body) =>
    dopingSweepScope(JSON.parse(body) as Schema<"DopingSweepRequest">),
};

interface Asked {
  body: string | null;
  scope: string | null;
}

const useAnswers = <Result>(
  route: Route<Result>,
  { body, waiting, timing }: Omit<Asked, "scope"> & Timed,
): Answers<Result> => {
  const [answers, setAnswers] = useState<Answers<Result>>(NOTHING);

  // With nothing to ask, the old curve goes at once, and does not return with new data.
  if (body === null && answers !== NOTHING) {
    setAnswers(NOTHING);
  }

  const [sender] = useState(() =>
    createLatestOnly<Result>({
      send: route.send,
      timing,
      onResult: (result, settled, changedAtMs) => {
        setAnswers({
          result,
          resultScope: route.scopeOf(settled),
          error: null,
          errorScope: null,
          settled,
          changedAtMs,
        });
      },
      onFailure: (error, settled, sent) => {
        setAnswers((previous) => ({
          ...previous,
          error,
          errorScope: route.scopeOf(sent),
          settled,
        }));
      },
    }),
  );
  useEffect(() => {
    sender.change(body, waiting);
  }, [sender, body, waiting]);
  // Leaving the page ends what is running, and no late answer can come in.
  useEffect(() => () => sender.dispose(), [sender]);

  return answers;
};

const useLongPending = (pending: boolean): boolean => {
  const [longPending, setLongPending] = useState(false);

  if (!pending && longPending) {
    setLongPending(false);
  }
  useEffect(() => {
    if (!pending) {
      return undefined;
    }
    const timer = setTimeout(() => {
      setLongPending(true);
    }, BUSY_AFTER_MS);

    return () => {
      clearTimeout(timer);
    };
  }, [pending]);

  return longPending;
};

const liveCalc = <Result>(
  answers: Answers<Result>,
  scope: string | null,
  busy: boolean,
): LiveCalc<Result> => {
  const current = answers.resultScope === scope;

  return {
    result: current ? answers.result : null,
    busy,
    stale:
      current &&
      answers.result !== null &&
      // As for busy: a fast request would otherwise flash the notes on every edit.
      (busy || answers.errorScope === scope),
    error: answers.errorScope === scope ? answers.error : null,
    changedAtMs: current ? answers.changedAtMs : null,
  };
};

interface Timed {
  waiting: boolean;
  timing: string;
}

const useLatest = <Result>(
  route: Route<Result>,
  { body, scope, waiting, timing }: Asked & Timed,
): LiveCalc<Result> => {
  const answers = useAnswers(route, { body, waiting, timing });
  // While interpolated values are on their way, the request has no measurements, so it differs too.
  const pending = body !== null && answers.settled !== body;
  const busy = useLongPending(pending) && pending;

  // The same object while nothing changes, so that what draws it can skip a render.
  return useMemo(() => liveCalc(answers, scope, busy), [answers, scope, busy]);
};

type DerivedRequests = Record<DerivedKind, Asked>;

const useDerivedCurve = (asked: Asked, timing: string): LiveCalc =>
  useLatest(CALC, { ...asked, waiting: false, timing });

/** Fixed order, as hooks must be; `prefix` keeps one screen's timing entries apart. */
const useDerivedCurves = (
  requests: DerivedRequests,
  prefix = "",
): Record<DerivedKind, LiveCalc> => {
  const chemical = useDerivedCurve(
    requests.chemical_potential,
    `${prefix}chemical_potential`,
  );
  const bands = useDerivedCurve(
    requests.seebeck_by_band,
    `${prefix}seebeck_by_band`,
  );
  const electrical = useDerivedCurve(
    requests.electrical_conductivity,
    `${prefix}electrical_conductivity`,
  );
  const thermal = useDerivedCurve(
    requests.thermal_conductivity,
    `${prefix}thermal_conductivity`,
  );
  const lorenz = useDerivedCurve(
    requests.lorenz_number,
    `${prefix}lorenz_number`,
  );
  const carriers = useDerivedCurve(
    requests.carrier_concentration_by_band,
    `${prefix}carrier_concentration_by_band`,
  );
  const powerFactor = useDerivedCurve(
    requests.power_factor,
    `${prefix}power_factor`,
  );
  const hallMobility = useDerivedCurve(
    requests.hall_mobility,
    `${prefix}hall_mobility`,
  );
  const weightedMobility = useDerivedCurve(
    requests.weighted_mobility,
    `${prefix}weighted_mobility`,
  );

  return useMemo(
    () => ({
      chemical_potential: chemical,
      seebeck_by_band: bands,
      electrical_conductivity: electrical,
      thermal_conductivity: thermal,
      lorenz_number: lorenz,
      carrier_concentration_by_band: carriers,
      power_factor: powerFactor,
      hall_mobility: hallMobility,
      weighted_mobility: weightedMobility,
    }),
    [
      chemical,
      bands,
      electrical,
      thermal,
      lorenz,
      carriers,
      powerFactor,
      hallMobility,
      weightedMobility,
    ],
  );
};

/** An answer may still be for data since removed: its curves can stay, its RMSE cannot. */
export const withSentRmse = (
  result: Schema<"CalcResponse"> | null,
  sent: ReadonlySet<string>,
): Schema<"CalcResponse"> | null => {
  if (result === null) {
    return null;
  }
  const rmse = Object.fromEntries(
    Object.entries(result.rmse ?? {}).filter(([quantity]) =>
      sent.has(quantity),
    ),
  );
  const issues = (result.issues ?? []).filter(
    (issue) => issue.scope !== "rmse" || sent.has(issue.quantity),
  );

  return Object.keys(rmse).length === Object.keys(result.rmse ?? {}).length &&
    issues.length === (result.issues ?? []).length
    ? result
    : { ...result, rmse, issues };
};

const useSentRmse = (live: LiveCalc, body: string | null): LiveCalc => {
  const sent = useMemo(
    () =>
      new Set(
        Object.keys(
          body === null
            ? {}
            : ((JSON.parse(body) as Schema<"CalcRequest">).measurements ?? {}),
        ),
      ),
    [body],
  );

  return useMemo(() => {
    const result = withSentRmse(live.result, sent);

    return result === live.result ? live : { ...live, result };
  }, [live, sent]);
};

const asked = <Request extends object>(
  request: Request | null,
  scopeOf: (request: Request) => string,
): Asked => ({
  body: request && JSON.stringify(request),
  scope: request && scopeOf(request),
});

type RequestState = Parameters<typeof calcRequest>[0];
type Models = Parameters<typeof calcRequest>[1];
type Panels = SessionState["chartPanels"];

const DERIVED_KINDS: readonly DerivedKind[] = [
  "chemical_potential",
  "seebeck_by_band",
  "electrical_conductivity",
  "thermal_conductivity",
  "carrier_concentration_by_band",
  "lorenz_number",
  "power_factor",
  "hall_mobility",
  "weighted_mobility",
];

const derivedRequests = (
  state: RequestState,
  models: Models,
  panels: Panels,
): DerivedRequests => {
  const { selection } = state;
  const model = models?.find(({ id }) => id === selection.model);
  const mode = fitModeOf(model, selection.fitMode);
  const wanted = new Set(
    panels
      .map((tab) => derivedKind(tab, mode))
      .filter((kind) => kindTakesScattering(kind, selection.scattering)),
  );

  return Object.fromEntries(
    DERIVED_KINDS.map((kind) => [
      kind,
      asked(
        wanted.has(kind) ? derivedRequest(state, models, kind, WIDE) : null,
        requestScope,
      ),
    ]),
  ) as DerivedRequests;
};

// The S, ρ and R_H curves preview without data, but are asked for only while a chart draws
// them or data need their RMSE, so that hidden tabs send nothing.
const measuredRequest = (
  state: RequestState,
  models: Models,
  panels: Panels,
) => {
  const { selection, data } = state;
  const model = models?.find(({ id }) => id === selection.model);
  const mode = fitModeOf(model, selection.fitMode);
  const hasData = mode?.quantities.some((q) => data[q] !== undefined) === true;

  return hasData || panels.some((tab) => drawsMeasuredCurves(tab, mode, data))
    ? calcRequest(state, models, WIDE)
    : null;
};

// Each kind of curve is asked for once, whichever charts show it, and only while one does.
const liveRequests = (
  state: RequestState,
  models: Models,
  {
    panels,
    sweepTemperatureK,
  }: {
    panels: Panels;
    sweepTemperatureK: SessionState["sweepTemperatureK"];
  },
) => ({
  measured: asked(measuredRequest(state, models, panels), requestScope),
  derived: derivedRequests(state, models, panels),
  diagram: asked(
    panels.includes("band_diagram") ? bandDiagramRequest(state, models) : null,
    bandDiagramScope,
  ),
  sweep: asked(
    panels.some((tab) => SWEEP_TABS.includes(tab))
      ? dopingSweepRequest(state, models, sweepTemperatureK)
      : null,
    dopingSweepScope,
  ),
});

export const useLiveCurves = (): LiveCurves => {
  const { data: models } = useModels();
  const selection = useSessionStore((state) => state.selection);
  const parameters = useSessionStore((state) => state.parameters);
  const data = useSessionStore((state) => state.data);
  const interpolation = useSessionStore((state) => state.interpolation);
  const panels = useSessionStore((state) => state.chartPanels);
  const sweepTemperatureK = useSessionStore((state) => state.sweepTemperatureK);
  const { measured, derived, diagram, sweep } = useMemo(
    () =>
      liveRequests(
        { selection, parameters, data, interpolation },
        models?.models,
        { panels, sweepTemperatureK },
      ),
    [
      selection,
      parameters,
      data,
      interpolation,
      models,
      panels,
      sweepTemperatureK,
    ],
  );
  const waiting = interpolation.enabled && interpolation.loading;
  const measuredCurves = useSentRmse(
    useLatest(CALC, { ...measured, waiting, timing: "measured" }),
    measured.body,
  );
  const derivedCurves = useDerivedCurves(derived);
  const diagramCurves = useLatest(BAND_DIAGRAM, {
    ...diagram,
    waiting: false,
    timing: "band_diagram",
  });
  const sweepCurves = useLatest(DOPING_SWEEP, {
    ...sweep,
    waiting: false,
    timing: "doping_sweep",
  });

  return useMemo(
    () => ({
      measured: measuredCurves,
      derived: derivedCurves,
      diagram: diagramCurves,
      sweep: sweepCurves,
    }),
    [measuredCurves, derivedCurves, diagramCurves, sweepCurves],
  );
};

export const useResultCurves = (
  enabled: boolean,
): {
  measured: LiveCalc;
  derived: Record<DerivedKind, LiveCalc>;
  sweep: LiveCalc<Schema<"DopingSweepResponse">>;
} => {
  const { data: models } = useModels();
  const selection = useSessionStore((state) => state.selection);
  const parameters = useSessionStore((state) => state.parameters);
  const data = useSessionStore((state) => state.data);
  const interpolation = useSessionStore((state) => state.interpolation);
  const sweepTemperatureK = useSessionStore((state) => state.sweepTemperatureK);
  const requests = useMemo(() => {
    const state = { selection, parameters, data, interpolation };
    const model = models?.models.find(({ id }) => id === selection.model);
    const mode = fitModeOf(model, selection.fitMode);
    const of = (request: Schema<"CalcRequest"> | null) => ({
      body: request && JSON.stringify(request),
      scope: request && requestScope(request),
    });
    const derivedOf = (kind: DerivedKind) =>
      of(
        enabled &&
          kindTakesScattering(kind, selection.scattering) &&
          mode?.curves.some((curve) => curve.kind === kind && curve.available)
          ? derivedRequest(state, models?.models, kind, WIDE)
          : null,
      );
    // One sweep for the Pisarenko and the Jonker chart, which differ only in what they draw.
    // Pisarenko needs R_H and Jonker ρ: in a mode with neither, both say so without asking.
    const sweepRequest =
      enabled &&
      mode?.quantities.some((q) => q === "resistivity" || q === "hall") === true
        ? dopingSweepRequest(state, models?.models, sweepTemperatureK)
        : null;

    return {
      measured: of(enabled ? calcRequest(state, models?.models, WIDE) : null),
      chemical_potential: derivedOf("chemical_potential"),
      seebeck_by_band: derivedOf("seebeck_by_band"),
      electrical_conductivity: derivedOf("electrical_conductivity"),
      thermal_conductivity: derivedOf("thermal_conductivity"),
      carrier_concentration_by_band: derivedOf("carrier_concentration_by_band"),
      lorenz_number: derivedOf("lorenz_number"),
      power_factor: derivedOf("power_factor"),
      hall_mobility: derivedOf("hall_mobility"),
      weighted_mobility: derivedOf("weighted_mobility"),
      sweep: {
        body: sweepRequest && JSON.stringify(sweepRequest),
        scope: sweepRequest && dopingSweepScope(sweepRequest),
      },
    };
  }, [
    enabled,
    selection,
    parameters,
    data,
    interpolation,
    models,
    sweepTemperatureK,
  ]);
  const waiting = interpolation.enabled && interpolation.loading;

  return {
    measured: useLatest(CALC, {
      ...requests.measured,
      waiting,
      timing: "result_measured",
    }),
    derived: useDerivedCurves(requests, "result_"),
    sweep: useLatest(DOPING_SWEEP, {
      ...requests.sweep,
      waiting: false,
      timing: "result_doping_sweep",
    }),
  };
};
