import { useEffect, useMemo, useState } from "react";

import { fitModeOf } from "@entities/fit-model/@x/session";
import {
  apiClient,
  ApiError,
  type Schema,
  UNEXPECTED_RESPONSE,
  unwrap,
} from "@shared/api";
import { createLatestOnly } from "@shared/lib/latest-only";

import {
  DERIVED_KINDS_ASKED,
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
  derivedBatchRequest,
  dopingSweepRequest,
  dopingSweepScope,
  kindRequest,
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
  /** The result, if any, is not for the current values: their answer is due, or failed. */
  behind?: boolean;
  /** Behind, and not following: no answer for a while, or a failed one. */
  outdated?: boolean;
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

const sendBatch = (
  body: string,
  signal: AbortSignal,
): Promise<Schema<"CalcBatchResponse">> =>
  unwrap(
    apiClient.POST("/api/calc/batch", {
      body: JSON.parse(body) as Schema<"CalcBatchRequest">,
      signal,
    }),
  );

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

/** No answer of any kind for a while. A drag's curves follow it, so they are not late. */
export const useLate = (pending: boolean, answers: unknown): boolean => {
  const [lateSince, setLateSince] = useState<{ answers: unknown } | null>(null);

  if (!pending && lateSince !== null) {
    setLateSince(null);
  }
  useEffect(() => {
    if (!pending) {
      return undefined;
    }
    const timer = setTimeout(() => {
      setLateSince({ answers });
    }, BUSY_AFTER_MS);

    return () => {
      clearTimeout(timer);
    };
  }, [pending, answers]);

  return pending && lateSince !== null && lateSince.answers === answers;
};

const liveCalc = <Result>(
  answers: Answers<Result>,
  scope: string | null,
  { pending, busy, late }: { pending: boolean; busy: boolean; late: boolean },
): LiveCalc<Result> => {
  const current = answers.resultScope === scope;
  const failed = answers.errorScope === scope;

  return {
    result: current ? answers.result : null,
    busy,
    stale:
      current &&
      answers.result !== null &&
      // As for busy: a fast request would otherwise flash the notes on every edit.
      (busy || failed),
    behind: pending || failed,
    outdated: late || failed,
    error: failed ? answers.error : null,
    changedAtMs: current ? answers.changedAtMs : null,
  };
};

interface Timed {
  waiting: boolean;
  timing: string;
}

const useCurve = <Result>(
  answers: Answers<Result>,
  { body, scope }: Asked,
): LiveCalc<Result> => {
  // While interpolated values are on their way, the request has no measurements, so it differs too.
  const pending = body !== null && answers.settled !== body;
  const busy = useLongPending(pending) && pending;
  const late = useLate(pending, answers);

  // The same object while nothing changes, so that what draws it can skip a render.
  return useMemo(
    () => liveCalc(answers, scope, { pending, busy, late }),
    [answers, scope, pending, busy, late],
  );
};

const useLatest = <Result>(
  route: Route<Result>,
  { body, scope, waiting, timing }: Asked & Timed,
): LiveCalc<Result> =>
  useCurve(useAnswers(route, { body, waiting, timing }), { body, scope });

type DerivedRequests = Record<DerivedKind, Asked>;
type DerivedAnswers = Record<DerivedKind, Answers<Schema<"CalcResponse">>>;
type BatchItem = Schema<"CalcBatchResponse">["results"][number];

/** The derived kinds of one set of values, as one batch, and each kind's own request. */
interface DerivedAsked {
  batch: Schema<"CalcBatchRequest"> | null;
  kinds: DerivedRequests;
}

const isDerived = (kind: string): kind is DerivedKind =>
  (DERIVED_KINDS_ASKED as readonly string[]).includes(kind);

/** Each kind's request as a body of its own, which its answer is matched to. */
const askedKinds = (batch: Schema<"CalcBatchRequest"> | null) =>
  Object.fromEntries(
    DERIVED_KINDS_ASKED.map((kind) => [
      kind,
      asked(
        batch?.kinds.includes(kind) === true ? kindRequest(batch, kind) : null,
        requestScope,
      ),
    ]),
  ) as DerivedRequests;

export const derivedAsked = (
  batch: Schema<"CalcBatchRequest"> | null,
): DerivedAsked => ({ batch, kinds: askedKinds(batch) });

type KindsSent = ReadonlyMap<DerivedKind, Asked>;

const kindsSent = (batch: string): KindsSent =>
  new Map(
    Object.entries(
      askedKinds(JSON.parse(batch) as Schema<"CalcBatchRequest">),
    ).filter((entry): entry is [DerivedKind, Asked] => entry[1].body !== null),
  );

// A kind already answered for these values keeps that answer: a request of its own would not
// have been sent again, and its chart need not draw it again.
const answered = (
  answers: Answers<Schema<"CalcResponse">>,
  body: string | null,
): boolean => answers.settled === body && answers.error === null;

/** Whether the body last given to the sender already asks for this kind with these values. */
const covers = (sent: KindsSent | null, kind: DerivedKind, own: Asked) =>
  sent?.get(kind)?.body === own.body;

/**
 * What to ask for: the kinds not yet answered for these values, so that a tab added or removed
 * calculates no answered kind again. While the body last given to the sender asks for all of them,
 * it stays, so that a tab removed during its request sends nothing after its answer. A new body
 * holds every kind not yet answered, including those the last one asks for: that one may still be
 * waiting to be sent, and the sender then never sends it.
 */
export const batchToSend = (
  { batch, kinds }: DerivedAsked,
  answers: DerivedAnswers,
  last: { body: string | null; kinds: KindsSent | null },
): string | null => {
  const unanswered = (batch?.kinds ?? [])
    .filter(isDerived)
    .filter((kind) => !answered(answers[kind], kinds[kind].body));

  if (batch === null || unanswered.length === 0) {
    return null;
  }

  return unanswered.every((kind) => covers(last.kinds, kind, kinds[kind]))
    ? last.body
    : JSON.stringify({ ...batch, kinds: unanswered });
};

const itemAnswer = (
  item: BatchItem | undefined,
): Schema<"CalcResponse"> | ApiError => {
  if (item === undefined) {
    return new ApiError(200, UNEXPECTED_RESPONSE, "No answer for this kind");
  }

  if (item.status === 200) {
    return item.result;
  }

  return new ApiError(
    item.status,
    item.error.code,
    item.error.message,
    item.error.details,
  );
};

/** The first item of each kind; an item of a kind not sent, or a repeat, is left out. */
const itemsByKind = (
  results: readonly BatchItem[],
): ReadonlyMap<string, BatchItem> => {
  const items = new Map<string, BatchItem>();
  for (const item of results) {
    if (!items.has(item.kind)) {
      items.set(item.kind, item);
    }
  }

  return items;
};

/** A malformed item, with neither its result nor its error, counts as no answer. */
const wellFormed = (item: BatchItem | undefined): BatchItem | undefined =>
  item !== undefined &&
  ((item.status === 200 && typeof item.result === "object") ||
    (item.status !== 200 && typeof item.error === "object"))
    ? item
    : undefined;

/**
 * Each kind sent gets the item of its kind, or an `unexpected_response` error if the answer has
 * none, so that no kind waits for ever.
 */
export const withBatchAnswer = (
  previous: DerivedAnswers,
  response: Schema<"CalcBatchResponse">,
  settled: string,
  changedAtMs: number | null,
): DerivedAnswers => {
  const items = itemsByKind(response.results);
  const next = { ...previous };
  let changed = false;
  for (const [kind, own] of kindsSent(settled)) {
    if (answered(previous[kind], own.body)) {
      continue;
    }
    changed = true;
    const answer = itemAnswer(wellFormed(items.get(kind)));
    next[kind] =
      answer instanceof ApiError
        ? {
            ...previous[kind],
            error: answer,
            errorScope: own.scope,
            settled: own.body,
          }
        : {
            result: answer,
            resultScope: own.scope,
            error: null,
            errorScope: null,
            settled: own.body,
            changedAtMs,
          };
  }

  return changed ? next : previous;
};

export const withBatchFailure = (
  previous: DerivedAnswers,
  error: ApiError,
  settled: string | null,
  sent: string,
): DerivedAnswers => {
  const next = { ...previous };
  for (const [kind, own] of kindsSent(sent)) {
    if (!answered(previous[kind], own.body)) {
      next[kind] = {
        ...previous[kind],
        error,
        errorScope: own.scope,
        settled: settled === null ? null : own.body,
      };
    }
  }

  return next;
};

const NO_ANSWER: Answers<Schema<"CalcResponse">> = NOTHING;
export const NO_DERIVED = Object.fromEntries(
  DERIVED_KINDS_ASKED.map((kind) => [kind, NO_ANSWER]),
) as DerivedAnswers;

/** With nothing to ask for a kind, its old curve goes at once, and does not return with new data. */
const withoutUnasked = (
  answers: DerivedAnswers,
  kinds: DerivedRequests,
): DerivedAnswers => {
  const unasked = DERIVED_KINDS_ASKED.filter(
    (kind) => kinds[kind].body === null && answers[kind] !== NOTHING,
  );

  return unasked.length === 0
    ? answers
    : {
        ...answers,
        ...Object.fromEntries(unasked.map((kind) => [kind, NOTHING])),
      };
};

/**
 * One request at a time for the derived kinds of the latest values that have no answer yet, so
 * that a slider step takes one of the client's calculations, however many tabs show derived
 * curves.
 */
const useDerivedAnswers = (
  requests: DerivedAsked,
  timing: string,
): DerivedAnswers => {
  const [answers, setAnswers] = useState<DerivedAnswers>(NO_DERIVED);
  const kept = withoutUnasked(answers, requests.kinds);

  if (kept !== answers) {
    setAnswers(kept);
  }
  const [last, setLast] = useState<string | null>(null);
  const lastKinds = useMemo(
    () => (last === null ? null : kindsSent(last)),
    [last],
  );
  const body = batchToSend(requests, kept, { body: last, kinds: lastKinds });

  if (body !== last) {
    setLast(body);
  }

  const [sender] = useState(() =>
    createLatestOnly<Schema<"CalcBatchResponse">>({
      send: sendBatch,
      timing,
      onResult: (response, settled, changedAtMs) => {
        setAnswers((previous) =>
          withBatchAnswer(previous, response, settled, changedAtMs),
        );
      },
      onFailure: (error, settled, sent) => {
        setAnswers((previous) =>
          withBatchFailure(previous, error, settled, sent),
        );
      },
    }),
  );
  useEffect(() => {
    sender.change(body, false);
  }, [sender, body]);
  useEffect(() => () => sender.dispose(), [sender]);

  return kept;
};

/** Fixed order, as hooks must be; `prefix` keeps one screen's timing entries apart. */
const useDerivedCurves = (
  requests: DerivedAsked,
  prefix = "",
): Record<DerivedKind, LiveCalc> => {
  const answers = useDerivedAnswers(requests, `${prefix}derived`);
  const { kinds } = requests;
  const chemical = useCurve(
    answers.chemical_potential,
    kinds.chemical_potential,
  );
  const bands = useCurve(answers.seebeck_by_band, kinds.seebeck_by_band);
  const electrical = useCurve(
    answers.electrical_conductivity,
    kinds.electrical_conductivity,
  );
  const thermal = useCurve(
    answers.thermal_conductivity,
    kinds.thermal_conductivity,
  );
  const lorenz = useCurve(answers.lorenz_number, kinds.lorenz_number);
  const carriers = useCurve(
    answers.carrier_concentration_by_band,
    kinds.carrier_concentration_by_band,
  );
  const powerFactor = useCurve(answers.power_factor, kinds.power_factor);
  const hallMobility = useCurve(answers.hall_mobility, kinds.hall_mobility);
  const weightedMobility = useCurve(
    answers.weighted_mobility,
    kinds.weighted_mobility,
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

const derivedRequests = (
  state: RequestState,
  models: Models,
  panels: Panels,
): DerivedAsked => {
  const { selection } = state;
  const model = models?.find(({ id }) => id === selection.model);
  const mode = fitModeOf(model, selection.fitMode);
  const wanted = new Set(
    panels
      .map((tab) => derivedKind(tab, mode))
      .filter((kind) => kindTakesScattering(kind, selection.scattering)),
  );

  // In a fixed order, so that the same tabs in another order ask the same.
  return derivedAsked(
    derivedBatchRequest(
      state,
      models,
      DERIVED_KINDS_ASKED.filter((kind) => wanted.has(kind)),
      WIDE,
    ),
  );
};

/**
 * Past this many points of one quantity, the RMSE waits until the values rest: with 3 × 2000
 * points each step of a drag sent 187 KB and the server took 355 ms over them, against 12 ms for
 * the curves alone. The curves follow the drag, and the RMSE says it is not current meanwhile.
 */
const RMSE_AT_REST_POINTS = 500;
// After the last change, before the debounce of the request itself.
const RMSE_REST_MS = 300;

const mostPoints = (request: Schema<"CalcRequest"> | null): number =>
  Math.max(
    0,
    ...Object.values(request?.measurements ?? {}).map(
      (points) => points?.temperature_k.length ?? 0,
    ),
  );

/** The same curves with no measurements, so with no RMSE to calculate. */
const curvesOnly = (
  request: Schema<"CalcRequest"> | null,
): Schema<"CalcRequest"> | null => {
  if (request === null || mostPoints(request) <= RMSE_AT_REST_POINTS) {
    return null;
  }

  return Object.fromEntries(
    Object.entries(request).filter(([key]) => key !== "measurements"),
  ) as Schema<"CalcRequest">;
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
) => {
  const measured = measuredRequest(state, models, panels);

  return {
    measured: asked(measured, requestScope),
    curvesOnly: asked(curvesOnly(measured), requestScope),
    ...otherRequests(state, models, { panels, sweepTemperatureK }),
  };
};

const otherRequests = (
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

/** True once `body` has stayed the same for `ms`. */
const useRested = (body: string | null, ms: number): boolean => {
  const [rested, setRested] = useState<string | null>(null);

  useEffect(() => {
    const timer = setTimeout(() => {
      setRested(body);
    }, ms);

    return () => {
      clearTimeout(timer);
    };
  }, [body, ms]);

  return rested === body;
};

type CalcResult = LiveCalc["result"];

/** The curves of one answer with the RMSE, and the points made from the data, of another. */
const mergedResult = (curves: CalcResult, rmse: CalcResult): CalcResult =>
  curves === null
    ? null
    : {
        ...curves,
        rmse: rmse?.rmse ?? {},
        ...(rmse?.measured_points === undefined
          ? {}
          : { measured_points: rmse.measured_points }),
        issues: [
          ...(curves.issues ?? []).filter((issue) => issue.scope !== "rmse"),
          ...(rmse?.issues ?? []).filter((issue) => issue.scope === "rmse"),
        ],
      };

/**
 * `result`, when given, is the merged result already made, so that the charts, which redraw for a
 * new result, do not redraw when only whether the RMSE is current changes.
 */
export const withRmseOf = (
  curves: LiveCalc,
  rmse: LiveCalc,
  rmseWaits: boolean,
  result: CalcResult = mergedResult(curves.result, rmse.result),
): LiveCalc => {
  return {
    ...curves,
    result,
    // At once, not after the usual pause before a busy request shows: a change of values makes
    // the RMSE shown that of earlier values.
    stale:
      curves.stale === true ||
      (result !== null && (rmseWaits || rmse.busy || rmse.stale === true)),
    // The points made from the data come with the RMSE, so a chart of them is behind with it.
    behind:
      curves.behind === true ||
      (result !== null &&
        rmse.error === null &&
        (rmseWaits || rmse.behind === true)),
    error: curves.error ?? rmse.error,
  };
};

/**
 * With many points, the curves alone follow each change, and the request with the data, for the
 * RMSE and the points made from them, goes once the values rest.
 */
const useMeasuredCurves = (
  measured: Asked,
  light: Asked,
  waiting: boolean,
): LiveCalc => {
  const dense = light.body !== null;
  // One sender for what the charts draw, which also takes the RMSE with fewer points, so its
  // answer stays across a change between the two; the other only for the RMSE of many points.
  const curves = useSentRmse(
    useLatest(CALC, {
      ...(dense ? light : measured),
      waiting,
      timing: "measured",
    }),
    measured.body,
  );
  const held = dense ? measured.body : null;
  const rested = useRested(held, RMSE_REST_MS);
  const rmse = useSentRmse(
    useLatest(CALC, {
      body: held,
      scope: dense ? measured.scope : null,
      waiting: waiting || !rested,
      timing: "measured_rmse",
    }),
    measured.body,
  );
  const rmseWaits = dense && (!rested || rmse.result === null);
  const result = useMemo(
    () => mergedResult(curves.result, rmse.result),
    [curves.result, rmse.result],
  );

  return useMemo(
    () => (dense ? withRmseOf(curves, rmse, rmseWaits, result) : curves),
    [dense, curves, rmse, rmseWaits, result],
  );
};

export const useLiveCurves = (): LiveCurves => {
  const { data: models } = useModels();
  const selection = useSessionStore((state) => state.selection);
  const parameters = useSessionStore((state) => state.parameters);
  const data = useSessionStore((state) => state.data);
  const interpolation = useSessionStore((state) => state.interpolation);
  const panels = useSessionStore((state) => state.chartPanels);
  const sweepTemperatureK = useSessionStore((state) => state.sweepTemperatureK);
  const {
    measured,
    curvesOnly: light,
    derived,
    diagram,
    sweep,
  } = useMemo(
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
  const measuredCurves = useMeasuredCurves(measured, light, waiting);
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

/** The derived kinds a mode offers for this scattering, which Results shows all of. */
const offeredKinds = (
  mode: ReturnType<typeof fitModeOf>,
  scattering: SessionState["selection"]["scattering"],
): DerivedKind[] =>
  DERIVED_KINDS_ASKED.filter(
    (kind) =>
      kindTakesScattering(kind, scattering) &&
      mode?.curves.some((curve) => curve.kind === kind && curve.available) ===
        true,
  );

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
    // One sweep for the Pisarenko and the Jonker chart, which differ only in what they draw.
    // Pisarenko needs R_H and Jonker ρ: in a mode with neither, both say so without asking.
    const sweepRequest =
      enabled &&
      mode?.quantities.some((q) => q === "resistivity" || q === "hall") === true
        ? dopingSweepRequest(state, models?.models, sweepTemperatureK)
        : null;

    return {
      measured: asked(
        enabled ? calcRequest(state, models?.models, WIDE) : null,
        requestScope,
      ),
      // Every derived curve in one request, which the API counts as one calculation.
      derived: derivedAsked(
        derivedBatchRequest(
          state,
          models?.models,
          enabled ? offeredKinds(mode, selection.scattering) : [],
          WIDE,
        ),
      ),
      sweep: asked(sweepRequest, dopingSweepScope),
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
    derived: useDerivedCurves(requests.derived, "result_"),
    sweep: useLatest(DOPING_SWEEP, {
      ...requests.sweep,
      waiting: false,
      timing: "result_doping_sweep",
    }),
  };
};
