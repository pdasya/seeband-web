import { useEffect, useMemo, useState } from "react";

import {
  apiClient,
  type BandDiagramRequest,
  type BandDiagramResponse,
  type CalcRequest,
  type CalcResponse,
  type DopingSweepRequest,
  type DopingSweepResponse,
} from "@/api/client";
import type { ApiError } from "@/api/errors";
import { useModels } from "@/api/queries";
import {
  derivedKind,
  kindTakesScattering,
  drawsMeasuredCurves,
  SWEEP_TABS,
  type DerivedKind,
} from "@/model/chartTabs";
import { LatestOnly } from "@/model/latestOnly";
import {
  bandDiagramRequest,
  bandDiagramScope,
  calcRequest,
  type CurveSpan,
  derivedRequest,
  dopingSweepRequest,
  dopingSweepScope,
  requestScope,
} from "@/model/liveCurves";
import { fitModeOf } from "@/model/selection";
import { useSessionStore } from "@/session/store";

// Charts show the model beyond the fit range, from 1 K to the last measured temperature.
const WIDE: CurveSpan = { wide: true };

// From the change, which includes the debounce. A quick answer shows no indicator, as it would
// only flicker.
const BUSY_AFTER_MS = 600;

export interface LiveCalc<Result = CalcResponse> {
  /** The latest answer, kept through later requests and errors, so that the chart stays. */
  result: Result | null;
  busy: boolean;
  stale?: boolean;
  error: ApiError | null;
  /**
   * When the values `result` answers were set, on `performance.now()`'s clock, for timing how long
   * a chart took to show them; null for an answer to values already left.
   */
  changedAtMs?: number | null;
}

export interface LiveCurves {
  /** The curves that measurements go with, and their RMSE. */
  measured: LiveCalc;
  /** Other curves, of each kind that a chart shows. */
  derived: Record<DerivedKind, LiveCalc>;
  /** The sketch of the bands, while a chart shows it. */
  diagram: LiveCalc<BandDiagramResponse>;
  /** S, σ and n_H against the doping, while a Pisarenko or Jonker chart shows them. */
  sweep: LiveCalc<DopingSweepResponse>;
}

interface Answers<Result> {
  result: Result | null;
  resultScope: string | null;
  error: ApiError | null;
  errorScope: string | null;
  /** The values that the last answer or failure ended. */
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

/** What to send a request's body with, and what its answer is of. */
interface Route<Result> {
  send: (body: string, signal: AbortSignal) => Promise<Result>;
  scopeOf: (body: string) => string;
}

const CALC: Route<CalcResponse> = {
  send: (body, signal) =>
    apiClient.postCalc(JSON.parse(body) as CalcRequest, signal),
  scopeOf: (body) => requestScope(JSON.parse(body) as CalcRequest),
};

const BAND_DIAGRAM: Route<BandDiagramResponse> = {
  send: (body, signal) =>
    apiClient.postBandDiagram(JSON.parse(body) as BandDiagramRequest, signal),
  scopeOf: (body) => bandDiagramScope(JSON.parse(body) as BandDiagramRequest),
};

const DOPING_SWEEP: Route<DopingSweepResponse> = {
  send: (body, signal) =>
    apiClient.postDopingSweep(JSON.parse(body) as DopingSweepRequest, signal),
  scopeOf: (body) => dopingSweepScope(JSON.parse(body) as DopingSweepRequest),
};

/** One request at a time for these values, with the state to show while it lasts. */
function useLatest<Result>(
  route: Route<Result>,
  body: string | null,
  scope: string | null,
  waiting: boolean,
  timing: string,
): LiveCalc<Result> {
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
}

type DerivedRequests = Record<
  DerivedKind,
  { body: string | null; scope: string | null }
>;

/**
 * The latest answer for each kind of curve, asked in a fixed order, as hooks must be. `prefix`
 * keeps the timing entries of one screen apart from another's.
 */
function useDerivedCurves(
  requests: DerivedRequests,
  prefix = "",
): Record<DerivedKind, LiveCalc> {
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
}

/**
 * The answer with the RMSE, and RMSE issues, only of the measurements the current request sends.
 * An answer may still be for data since removed: its curves can stay, its comparison cannot.
 */
export function withSentRmse(
  result: CalcResponse | null,
  sent: ReadonlySet<string>,
): CalcResponse | null {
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
}

function useSentRmse(live: LiveCalc, body: string | null): LiveCalc {
  const sent = useMemo(
    () =>
      new Set(
        Object.keys(
          body === null
            ? {}
            : ((JSON.parse(body) as CalcRequest).measurements ?? {}),
        ),
      ),
    [body],
  );
  const result = useMemo(
    () => withSentRmse(live.result, sent),
    [live.result, sent],
  );
  return result === live.result ? live : { ...live, result };
}

/** Curves and RMSE for the current values, from the server. */
export function useLiveCurves(): LiveCurves {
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
    // A mobility under another law has no curve, and its chart says so without asking.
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
  // New interpolated values are on their way, and the old ones are for another range.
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
}

/**
 * Curves for a summary of a fit: the measured ones, with their RMSE and the total of S, and each
 * other kind the mode offers. With `enabled` false it asks for nothing.
 */
export function useResultCurves(enabled: boolean): {
  measured: LiveCalc;
  derived: Record<DerivedKind, LiveCalc>;
  sweep: LiveCalc<DopingSweepResponse>;
} {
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
    const of = (request: CalcRequest | null) => ({
      body: request && JSON.stringify(request),
      scope: request && requestScope(request),
    });
    // A mobility under another law has no curve, and its chart says so without asking.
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
}
