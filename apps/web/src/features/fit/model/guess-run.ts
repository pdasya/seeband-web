import { isLegacyDpb } from "@entities/fit-model";
import {
  fitRequest,
  type GuessOutcome,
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

import {
  carriedValues,
  modeOrder,
  sameSelection,
  signConflict,
  signedLike,
  startBody,
  withEditsHeld,
} from "./guess-steps";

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
  // What the user typed in the mode on screen counts in a mode the estimate falls back to.
  const selectedMode = state.selection.fitMode;
  const typed =
    selectedMode === null ? new Set<string>() : typedIn(state, selectedMode);
  for (const mode of modeOrder(state, model)) {
    const carried = carriedValues({ state, typed, mode, selectedMode });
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

    if (intent === "requested") {
      return built.request;
    }

    return withEditsHeld({
      request: built.request,
      mode,
      scattering: state.selection.scattering,
      edited: new Set([...typedIn(state, mode.id), ...Object.keys(carried)]),
    });
  }

  return null;
};

type FitMode = Schema<"ModelResponse">["fit_modes"][number];

/** The estimate's values for one mode, less those held, fixed or (automatically) typed in. */
const guessedValues = (
  mode: FitMode,
  answer: Schema<"StartResponse">,
  intent: "automatic" | "requested",
): Record<string, number> => {
  const { id, parameters: specs } = mode;
  const edited = typedIn(store(), id);

  return Object.fromEntries(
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
        return [[name, signedLike(value, store().parameters[id]?.[name])]];
      }

      return [[name, value]];
    }),
  );
};

const applyAnswer = ({
  answer,
  model,
  intent,
  now,
}: {
  answer: Schema<"StartResponse">;
  model: Schema<"ModelResponse">;
  intent: "automatic" | "requested";
  now: Schema<"MeasurementResponse">;
}): void => {
  const modes = model.fit_modes.map((mode) => ({
    fitMode: mode.id,
    values: guessedValues(mode, answer, intent),
  }));
  // The start it was sent fits best: nothing new to put in any mode.
  const changed = modes.filter(
    ({ fitMode, values }) =>
      answer.source !== "given" &&
      Object.entries(values).some(
        ([name, value]) => store().parameters[fitMode]?.[name] !== value,
      ),
  );
  const conflict = signConflict(answer);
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
      neural: answer.source === "net",
      plain: model.id === "dpb",
      fitModes: changed.map(({ fitMode }) => fitMode),
      warnings: [...warnings],
    },
    model.id,
    now,
  );
};

/** The rows the estimate was asked for, while nothing it depends on has changed since. */
const stillCurrent = (
  selection: SessionState["selection"],
  parameterEdits: SessionState["parameterEdits"],
  measurement: Schema<"MeasurementResponse">,
): Schema<"MeasurementResponse"> | null => {
  const now = store().data.seebeck?.measurement;

  return sameSelection(store().selection, selection) &&
    // A change of mode is no edit: the answer still fills what is not the user's.
    store().parameterEdits === parameterEdits &&
    now !== undefined &&
    sameRows(now, measurement)
    ? now
    : null;
};

const finishFailed = (
  now: Schema<"MeasurementResponse"> | null,
  model: string,
  error: unknown,
): void => {
  if (now === null) {
    store().guessDropped();
  } else {
    store().guessFinished(failure(error), model, now);
  }
};

const release = (own: AbortController, model: string): void => {
  // An estimate that never came leaves its loads new, so the next look at them tries again.
  if (own.signal.aborted) {
    forgetLoads(model);
  }

  if (controller === own) {
    controller = null;
  }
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
  const current = () => stillCurrent(selection, parameterEdits, measurement);
  try {
    const answer = await unwrap(
      apiClient.POST("/api/start", {
        body: startBody(request, store().data.hall?.measurement),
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
    applyAnswer({ answer, model, intent, now });
  } catch (error) {
    if (!own.signal.aborted) {
      finishFailed(current(), model.id, error);
    }
  } finally {
    release(own, model.id);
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
