import { useEffect, useMemo, useState } from "react";

import { fitModeOf } from "@entities/fit-model/@x/session";
import { apiClient, type ApiError, type Schema, unwrap } from "@shared/api";
import { LatestOnly } from "@shared/lib/latest-only";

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
import { useSessionStore } from "../model/store";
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

const useLatest = <Result>(
  route: Route<Result>,
  body: string | null,
  scope: string | null,
  waiting: boolean,
  timing: string,
): LiveCalc<Result> => {
  const [answers, setAnswers] = useState<Answers<Result>>(NOTHING);

  // With nothing to ask, the old curve goes at once, and does not return with new data.
  if (body === null && answers !== NOTHING) {
    setAnswers(NOTHING);
  }

  const [sender] = useState(
    () =>
      new LatestOnly<Result>({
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

  // While interpolated values are on their way, the request has no measurements, so it differs too.
  const pending = body !== null && answers.settled !== body;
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

  return {
    result: answers.resultScope === scope ? answers.result : null,
    busy: pending && longPending,
    stale:
      answers.resultScope === scope &&
      answers.result !== null &&
      // As for busy: a fast request would otherwise flash the notes on every edit.
      ((pending && longPending) || answers.errorScope === scope),
    error: answers.errorScope === scope ? answers.error : null,
    changedAtMs: answers.resultScope === scope ? answers.changedAtMs : null,
  };
};

type DerivedRequests = Record<
  DerivedKind,
  { body: string | null; scope: string | null }
>;

/** Fixed order, as hooks must be; `prefix` keeps one screen's timing entries apart. */
const useDerivedCurves = (
  requests: DerivedRequests,
  prefix = "",
): Record<DerivedKind, LiveCalc> => {
  const {
    chemical_potential: chemical,
    seebeck_by_band: bands,
    electrical_conductivity: electrical,
    thermal_conductivity: thermal,
    carrier_concentration_by_band: carriers,
    lorenz_number: lorenz,
    power_factor: powerFactor,
    hall_mobility: hallMobility,
    weighted_mobility: weightedMobility,
  } = requests;

  return {
    chemical_potential: useLatest(
      CALC,
      chemical.body,
      chemical.scope,
      false,
      `${prefix}chemical_potential`,
    ),
    seebeck_by_band: useLatest(
      CALC,
      bands.body,
      bands.scope,
      false,
      `${prefix}seebeck_by_band`,
    ),
    electrical_conductivity: useLatest(
      CALC,
      electrical.body,
      electrical.scope,
      false,
      `${prefix}electrical_conductivity`,
    ),
    thermal_conductivity: useLatest(
      CALC,
      thermal.body,
      thermal.scope,
      false,
      `${prefix}thermal_conductivity`,
    ),
    lorenz_number: useLatest(
      CALC,
      lorenz.body,
      lorenz.scope,
      false,
      `${prefix}lorenz_number`,
    ),
    carrier_concentration_by_band: useLatest(
      CALC,
      carriers.body,
      carriers.scope,
      false,
      `${prefix}carrier_concentration_by_band`,
    ),
    power_factor: useLatest(
      CALC,
      powerFactor.body,
      powerFactor.scope,
      false,
      `${prefix}power_factor`,
    ),
    hall_mobility: useLatest(
      CALC,
      hallMobility.body,
      hallMobility.scope,
      false,
      `${prefix}hall_mobility`,
    ),
    weighted_mobility: useLatest(
      CALC,
      weightedMobility.body,
      weightedMobility.scope,
      false,
      `${prefix}weighted_mobility`,
    ),
  };
};

/** An answer may still be for data since removed: its curves can stay, its RMSE cannot. */
export const withSentRmse = (
  result: Schema<"CalcResponse"> | null,
  sent: ReadonlySet<string>,
): Schema<"CalcResponse"> | null => {
  if (result === null) return null;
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
  const result = useMemo(
    () => withSentRmse(live.result, sent),
    [live.result, sent],
  );

  return result === live.result ? live : { ...live, result };
};

export const useLiveCurves = (): LiveCurves => {
  const { data: models } = useModels();
  const selection = useSessionStore((state) => state.selection);
  const parameters = useSessionStore((state) => state.parameters);
  const data = useSessionStore((state) => state.data);
  const interpolation = useSessionStore((state) => state.interpolation);
  const panels = useSessionStore((state) => state.chartPanels);
  const sweepTemperatureK = useSessionStore((state) => state.sweepTemperatureK);

  // Each kind of curve is asked for once, whichever charts show it, and only while one does.
  const { measured, derived, diagram, sweep } = useMemo(() => {
    const state = { selection, parameters, data, interpolation };
    const model = models?.models.find(({ id }) => id === selection.model);
    const mode = fitModeOf(model, selection.fitMode);
    // The S, ρ and R_H curves preview without data, but are asked for only while a chart draws
    // them or data need their RMSE, so that hidden tabs send nothing.
    const hasData =
      mode?.quantities.some((q) => data[q] !== undefined) === true;
    const measuredRequest =
      hasData || panels.some((tab) => drawsMeasuredCurves(tab, mode, data))
        ? calcRequest(state, models?.models, WIDE)
        : null;
    const asked = new Set(
      panels
        .map((tab) => derivedKind(tab, mode))
        .filter((kind) => kindTakesScattering(kind, selection.scattering)),
    );
    const derivedOf = (kind: DerivedKind) => {
      const request = asked.has(kind)
        ? derivedRequest(state, models?.models, kind, WIDE)
        : null;

      return {
        body: request && JSON.stringify(request),
        scope: request && requestScope(request),
      };
    };
    const diagramRequest = panels.includes("band_diagram")
      ? bandDiagramRequest(state, models?.models)
      : null;
    const sweepRequest = panels.some((tab) => SWEEP_TABS.includes(tab))
      ? dopingSweepRequest(state, models?.models, sweepTemperatureK)
      : null;

    return {
      measured: {
        body: measuredRequest && JSON.stringify(measuredRequest),
        scope: measuredRequest && requestScope(measuredRequest),
      },
      derived: {
        chemical_potential: derivedOf("chemical_potential"),
        seebeck_by_band: derivedOf("seebeck_by_band"),
        electrical_conductivity: derivedOf("electrical_conductivity"),
        thermal_conductivity: derivedOf("thermal_conductivity"),
        carrier_concentration_by_band: derivedOf(
          "carrier_concentration_by_band",
        ),
        lorenz_number: derivedOf("lorenz_number"),
        power_factor: derivedOf("power_factor"),
        hall_mobility: derivedOf("hall_mobility"),
        weighted_mobility: derivedOf("weighted_mobility"),
      },
      diagram: {
        body: diagramRequest && JSON.stringify(diagramRequest),
        scope: diagramRequest && bandDiagramScope(diagramRequest),
      },
      sweep: {
        body: sweepRequest && JSON.stringify(sweepRequest),
        scope: sweepRequest && dopingSweepScope(sweepRequest),
      },
    };
  }, [
    selection,
    parameters,
    data,
    interpolation,
    models,
    panels,
    sweepTemperatureK,
  ]);
  const waiting = interpolation.enabled && interpolation.loading;

  return {
    measured: useSentRmse(
      useLatest(CALC, measured.body, measured.scope, waiting, "measured"),
      measured.body,
    ),
    derived: useDerivedCurves(derived),
    diagram: useLatest(
      BAND_DIAGRAM,
      diagram.body,
      diagram.scope,
      false,
      "band_diagram",
    ),
    sweep: useLatest(
      DOPING_SWEEP,
      sweep.body,
      sweep.scope,
      false,
      "doping_sweep",
    ),
  };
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
    measured: useLatest(
      CALC,
      requests.measured.body,
      requests.measured.scope,
      waiting,
      "result_measured",
    ),
    derived: useDerivedCurves(requests, "result_"),
    sweep: useLatest(
      DOPING_SWEEP,
      requests.sweep.body,
      requests.sweep.scope,
      false,
      "result_doping_sweep",
    ),
  };
};
