import { isLegacyDpb, visibleParameters } from "@entities/fit-model";
import {
  fitRequest,
  type GuessOutcome,
  type HallSignConflict,
  type SessionState,
  useSessionStore,
} from "@entities/session";
import {
  apiClient,
  ApiError,
  NETWORK_ERROR,
  type Schema,
  unwrap,
} from "@shared/api";

let controller: AbortController | null = null;

const store = () => useSessionStore.getState();

export const guessModel = (
  models: readonly Schema<"ModelResponse">[] | undefined,
  selected = "dpb",
  selection?: SessionState["selection"],
): Schema<"ModelResponse"> | undefined => {
  if (selection !== undefined && isLegacyDpb(selection)) {
    return undefined;
  }

  return models?.find(({ id }) => id === selected);
};

const failure = (error: unknown): GuessOutcome => ({
  kind: "failed",
  code: error instanceof ApiError ? error.code : NETWORK_ERROR,
  warnings: [],
});

const sameRows = (
  a: Schema<"MeasurementResponse">,
  b: Schema<"MeasurementResponse">,
): boolean =>
  a.temperature_k.length === b.temperature_k.length &&
  a.temperature_k.every((value, index) => value === b.temperature_k[index]) &&
  a.values.every((value, index) => value === b.values[index]);

export const typedIn = (state: SessionState, mode: string): Set<string> => {
  const values = state.parameters[mode] ?? {};
  const guessed = state.guessedParameters[mode] ?? {};

  return new Set(
    Object.entries(values)
      .filter(([name, value]) => guessed[name] !== value)
      .map(([name]) => name),
  );
};

/**
 * While data of the selected mode are still to come, the mode using most of the loaded data (S at
 * least). Points outside the fit range are left out, and what the user set by hand is held.
 */
export const startRequest = (
  state: SessionState,
  models: readonly Schema<"ModelResponse">[],
  intent: "automatic" | "requested",
): Schema<"FitApiRequest"> | null => {
  const model = models.find(({ id }) => id === state.selection.model);

  if (model === undefined) {
    return null;
  }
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
    selectedMode === null ? new Set<string>() : typedIn(state, selectedMode);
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
    ) {
      continue;
    }
    const request = built.request;

    if (intent === "requested") {
      return request;
    }
    const edited = new Set([
      ...typedIn(state, mode.id),
      ...Object.keys(carried),
    ]);
    const fitted = visibleParameters(mode, state.selection.scattering)
      .filter(({ role }) => role === "fitted")
      .map(({ name }) => name);
    const held = [
      ...new Set([
        ...(request.held ?? []),
        ...fitted.filter((name) => edited.has(name)),
      ]),
    ].sort();

    if (fitted.every((name) => held.includes(name))) {
      return null;
    }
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
};

/**
 * Carrier type from the sign of S, then a short fit on a few points. An edit while it waits wins,
 * as does S going away; held, fixed and hand-set values stay.
 */
export const runGuess = async (
  model: Schema<"ModelResponse">,
  models: readonly Schema<"ModelResponse">[],
  measurement: Schema<"MeasurementResponse">,
  intent: "automatic" | "requested" = "requested",
): Promise<void> => {
  if (isLegacyDpb(store().selection)) {
    return;
  }
  const request = startRequest(store(), models, intent);

  if (request === null) {
    return;
  }
  controller?.abort();
  const own = new AbortController();
  controller = own;
  const { parameterEdits, selection } = store();
  store().guessStarted();
  const current = (): Schema<"MeasurementResponse"> | null => {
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
    const answer = await unwrap(
      apiClient.POST("/api/start", {
        body:
          request.measurements.hall === undefined && hall !== undefined
            ? {
                ...request,
                hall_check: {
                  temperature_k: [...hall.temperature_k],
                  values: [...hall.values],
                },
              }
            : request,
        signal: own.signal,
      }),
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
      const edited = typedIn(store(), id);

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
            ) {
              return [];
            }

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
    if (own.signal.aborted) {
      forgetLoads(model.id);
    }

    if (controller === own) {
      controller = null;
    }
  }
};

/** A fit starts from the values on screen, so a late guess must not change them. */
export const dropGuess = (): void => {
  if (controller !== null) {
    controller.abort();
    controller = null;
    store().guessDropped();
  }
};

const seenByModel = new Map<string, WeakSet<Schema<"MeasurementResponse">>>();
const lastByModel = new Map<string, Schema<"MeasurementResponse">>();

const forgetLoads = (model: string): void => {
  for (const map of [seenByModel, lastByModel]) {
    for (const key of [...map.keys()]) {
      if (key === model || key.startsWith(`${model}:`)) {
        map.delete(key);
      }
    }
  }
};

/** A tab revisit or a new table mapping can bring back the same rows, which is not a new load. */
export const isNewLoad = (
  measurement: Schema<"MeasurementResponse"> | undefined,
  model = "dpb",
): boolean => {
  const seen =
    seenByModel.get(model) ?? new WeakSet<Schema<"MeasurementResponse">>();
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
};
