import { apiClient, type FitRequest } from "@/api/client";
import { ApiError, NETWORK_ERROR } from "@/api/errors";
import { fitRequest } from "@/model/fitRequest";
import { visibleParameters } from "@/model/parameters";
import type { ModelDescription } from "@/model/selection";
import {
  useSessionStore,
  type GuessOutcome,
  type HallSignConflict,
  type Measurement,
  type SessionState,
} from "@/session/store";

let controller: AbortController | null = null;

function store() {
  return useSessionStore.getState();
}

/** Legacy DPB (m_eff, band gap) fits on the verified method, which the start estimate does not use. */
export function isLegacyDpb(selection: SessionState["selection"]): boolean {
  return selection.model === "dpb" && selection.parameterization === undefined;
}

/**
 * TPB's final fit lands in another place from another start, which the benchmark showed worse on
 * one sample in three it changed, so it keeps its start until its grid fit (as nested DPB's) lands.
 */
export const NO_ESTIMATE_YET = new Set(["tpb"]);

/** The selected model, when start values can be estimated for it: any but legacy DPB and TPB. */
export function guessModel(
  models: readonly ModelDescription[] | undefined,
  selected = "dpb",
  selection?: SessionState["selection"],
): ModelDescription | undefined {
  if (selection !== undefined && isLegacyDpb(selection)) return undefined;
  if (NO_ESTIMATE_YET.has(selected)) return undefined;
  return models?.find(({ id }) => id === selected);
}

function failure(error: unknown): GuessOutcome {
  return {
    kind: "failed",
    code: error instanceof ApiError ? error.code : NETWORK_ERROR,
    warnings: [],
  };
}

function sameRows(a: Measurement, b: Measurement): boolean {
  return (
    a.temperature_k.length === b.temperature_k.length &&
    a.temperature_k.every((value, index) => value === b.temperature_k[index]) &&
    a.values.every((value, index) => value === b.values[index])
  );
}

/** Parameters of a mode the user set by hand: an automatic estimate leaves them as they are. */
function editedIn(state: SessionState, mode: string): Set<string> {
  const values = state.parameters[mode] ?? {};
  const guessed = state.guessedParameters[mode] ?? {};
  return new Set(
    Object.entries(values)
      .filter(([name, value]) => guessed[name] !== value)
      .map(([name]) => name),
  );
}

/**
 * The fit request the estimate starts from: the selected fit mode, or, while some of its data are
 * still to come, the mode of the model that uses the most of the data loaded (S at least). Points
 * outside the fit range are left out, as in a fit. An automatic estimate also holds what the user
 * set by hand.
 */
export function startRequest(
  state: SessionState,
  models: readonly ModelDescription[],
  intent: "automatic" | "requested",
): FitRequest | null {
  const model = models.find(({ id }) => id === state.selection.model);
  if (model === undefined) return null;
  const order = [
    ...model.fit_modes.filter(({ id }) => id === state.selection.fitMode),
    ...model.fit_modes
      .filter(
        ({ id, disabled, quantities }) =>
          id !== state.selection.fitMode &&
          !disabled &&
          quantities.includes("seebeck") &&
          quantities.every((q) => state.data[q] !== undefined),
      )
      .sort((a, b) => b.quantities.length - a.quantities.length),
  ];
  // What the user typed in the mode on screen counts in a mode the estimate falls back to.
  const selectedMode = state.selection.fitMode;
  const typed =
    selectedMode === null ? new Set<string>() : editedIn(state, selectedMode);
  for (const mode of order) {
    const names = new Set(mode.parameters.map(({ name }) => name));
    const carried = Object.fromEntries(
      [...typed]
        .filter((name) => mode.id !== selectedMode && names.has(name))
        .flatMap((name) => {
          const value = state.parameters[selectedMode ?? ""]?.[name];
          return value === undefined ? [] : [[name, value]];
        }),
    );
    const built = fitRequest(
      {
        ...state,
        parameters: {
          ...state.parameters,
          [mode.id]: { ...state.parameters[mode.id], ...carried },
        },
        selection: { ...state.selection, fitMode: mode.id },
      },
      models,
    );
    if (
      !("request" in built) ||
      built.request.measurements.seebeck === undefined
    )
      continue;
    const request = built.request;
    if (intent === "requested") return request;
    const edited = new Set([
      ...editedIn(state, mode.id),
      ...Object.keys(carried),
    ]);
    // Only what this scattering shows: a value kept for another one is no part of this fit.
    const fitted = visibleParameters(mode, state.selection.scattering)
      .filter(({ role }) => role === "fitted")
      .map(({ name }) => name);
    const held = [
      ...new Set([
        ...(request.held ?? []),
        ...fitted.filter((name) => edited.has(name)),
      ]),
    ].sort();
    // At least one value must stay free, or there is nothing to estimate.
    if (fitted.every((name) => held.includes(name))) return null;
    const bounds = Object.fromEntries(
      Object.entries(request.bounds ?? {}).filter(
        ([name]) => !held.includes(name),
      ),
    );
    return {
      ...request,
      bounds,
      ...(held.length === 0 ? {} : { held }),
    };
  }
  return null;
}

/**
 * Estimates start values from the data in the fit range (`POST /api/start`): the carrier type from
 * the sign of S, then a short fit on a few points. They go into every fit mode of the model that
 * has those parameters; held and fixed values stay, and an automatic estimate keeps what the user
 * set by hand. An edit while it waits wins, as the user has moved on from these values, and so
 * does S going away, as they would describe nothing on screen.
 */
export async function runGuess(
  model: ModelDescription,
  models: readonly ModelDescription[],
  measurement: Measurement,
  intent: "automatic" | "requested" = "requested",
): Promise<void> {
  if (isLegacyDpb(store().selection)) return;
  const request = startRequest(store(), models, intent);
  if (request === null) return;
  controller?.abort();
  const own = new AbortController();
  controller = own;
  const { parameterEdits, selection } = store();
  store().guessStarted();
  // The data this answer is still about, if the user has not moved on.
  const current = (): Measurement | null => {
    const now = store().data.seebeck?.measurement;
    const chosen = store().selection;
    return chosen.scattering === selection.scattering &&
      chosen.model === selection.model &&
      chosen.bandConfiguration === selection.bandConfiguration &&
      chosen.bands === selection.bands &&
      chosen.parameterization === selection.parameterization &&
      chosen.carrierType === selection.carrierType &&
      chosen.minTemperatureK === selection.minTemperatureK &&
      chosen.maxTemperatureK === selection.maxTemperatureK &&
      // A change of mode is no edit: the answer still fills what is not the user's.
      store().parameterEdits === parameterEdits &&
      now !== undefined &&
      sameRows(now, measurement)
      ? now
      : null;
  };
  try {
    // R_H that the mode does not fit still goes along, for the check of its sign against S.
    const hall = store().data.hall?.measurement;
    const answer = await apiClient.postStart(
      request.measurements.hall === undefined && hall !== undefined
        ? {
            ...request,
            hall_check: {
              temperature_k: [...hall.temperature_k],
              values: [...hall.values],
            },
          }
        : request,
      own.signal,
    );
    if (own.signal.aborted) {
      return;
    }
    const now = current();
    if (now === null) {
      store().guessDropped();
      return;
    }
    const modes = model.fit_modes.map(({ id, parameters: specs }) => {
      const edited = editedIn(store(), id);
      return {
        fitMode: id,
        values: Object.fromEntries(
          specs.flatMap(({ name, role }) => {
            const value = answer.values[name];
            if (
              value === undefined ||
              // A fixed value stays, but for a one-band mass, whose sign is the carrier type.
              (role === "fixed" && name !== "band_mass") ||
              store().held[id]?.includes(name) ||
              (intent === "automatic" && edited.has(name))
            )
              return [];
            if (role === "fixed") {
              const previous = store().parameters[id]?.[name];
              const magnitude =
                previous === undefined ? undefined : Math.abs(previous);
              return [
                [
                  name,
                  magnitude === undefined
                    ? value
                    : Math.sign(value) * magnitude,
                ],
              ];
            }
            return [[name, value]];
          }),
        ),
      };
    });
    // The start it was sent fits best: nothing new to put in any mode.
    const changed = modes.filter(
      ({ fitMode, values }) =>
        answer.source !== "given" &&
        Object.entries(values).some(
          ([name, value]) => store().parameters[fitMode]?.[name] !== value,
        ),
    );
    const conflict: HallSignConflict | null = !answer.hall_sign_conflict
      ? null
      : answer.carrier_type === "n"
        ? "hall_positive_on_n"
        : "hall_negative_on_p";
    const warnings = conflict === null ? [] : [conflict];
    if (changed.length === 0) {
      store().guessFinished(
        { kind: "unchanged", warnings: [...warnings] },
        model.id,
        now,
      );
      return;
    }
    store().guessApplied(
      modes,
      {
        kind: "applied",
        fitModes: changed.map(({ fitMode }) => fitMode),
        warnings: [...warnings],
      },
      model.id,
      now,
    );
  } catch (error) {
    if (!own.signal.aborted) {
      const now = current();
      if (now === null) {
        store().guessDropped();
      } else {
        store().guessFinished(failure(error), model.id, now);
      }
    }
  } finally {
    // An estimate that never came leaves its loads new, so the next look at them tries again.
    if (own.signal.aborted) forgetLoads(model.id);
    if (controller === own) {
      controller = null;
    }
  }
}

/**
 * Ends a guess on its way, for a fit: that starts from the values on screen, so they must stay the
 * ones it uses, even if it ends before the answer comes.
 */
export function dropGuess(): void {
  if (controller !== null) {
    controller.abort();
    controller = null;
    store().guessDropped();
  }
}

const seenByModel = new Map<string, WeakSet<Measurement>>();
const lastByModel = new Map<string, Measurement>();

/** Forgets the loads seen for a model, keyed `model` or `model:quantity`. */
function forgetLoads(model: string): void {
  for (const map of [seenByModel, lastByModel]) {
    for (const key of [...map.keys()]) {
      if (key === model || key.startsWith(`${model}:`)) map.delete(key);
    }
  }
}

/**
 * Whether a measurement just came from a new load. Coming back to a tab brings back the same
 * data, and a new mapping of a table can read the same rows, which are no such thing.
 */
export function isNewLoad(
  measurement: Measurement | undefined,
  model = "dpb",
): boolean {
  const seen = seenByModel.get(model) ?? new WeakSet<Measurement>();
  seenByModel.set(model, seen);
  const last = lastByModel.get(model);
  if (measurement === undefined) {
    lastByModel.delete(model);
    return false;
  }
  const known = seen.has(measurement) || (last && sameRows(last, measurement));
  seen.add(measurement);
  lastByModel.set(model, measurement);
  return known !== true;
}
