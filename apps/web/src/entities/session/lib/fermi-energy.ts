import {
  bandInputs,
  compositionBands,
  heldOf,
  parameterValues,
  type Selection,
  twoBandDegeneracy,
} from "@entities/fit-model/@x/session";
import { apiClient, ApiError, type Schema, unwrap } from "@shared/api";

import type { SessionContent, SessionFile } from "../model/session-file";
import type { FermiEnergyNotes, FitRun } from "../model/store";

/**
 * Files saved before version 6 fill the bands of every model but newer DPB by E_F at 0 K. The API
 * turns each such point into μ at 300 K with the same carriers, and so the same curves.
 */

const FERMI_ENERGY = "fermi_energy";
const LEVEL = "mu_300_k";
/** μ at 0 K of a fit, as its answer names it; E_F was that level. */
const LEVEL_AT_0_K = "derived_mu_0_k";

type Mode = Schema<"FitModeResponse">;
type Values = Readonly<Record<string, number>>;
type Bounds = Schema<"BoundsInput">;
type FitResult = Schema<"FitResponse">;

export interface ConvertedContent {
  content: SessionContent;
  /** Null where the file had no E_F. */
  notes: FermiEnergyNotes | null;
}

interface Level {
  mu: number;
  /** dμ/dE_F, where μ depends on E_F alone. */
  perFermiEnergy: number | null;
  bounds: Bounds | null;
}

interface Described {
  model: string;
  mode: Mode;
}

const describedModes = async (): Promise<Map<string, Described>> => {
  const lists = await Promise.all(
    (["explicit_fermi_v1", "band_composition_v1"] as const).map(
      (parameterization) =>
        unwrap(
          apiClient.GET("/api/models", {
            params: { query: { parameterization } },
          }),
        ),
    ),
  );

  return new Map(
    lists.flatMap(({ models }) =>
      models.flatMap((model) =>
        model.fit_modes.map(
          (mode) => [mode.id, { model: model.id, mode }] as const,
        ),
      ),
    ),
  );
};

const without = <T>(
  values: Readonly<Record<string, T>>,
  name: string,
): Record<string, T> =>
  Object.fromEntries(Object.entries(values).filter(([key]) => key !== name));

/** `value` under `name`, or nothing where there is none. */
const given = <T>(
  name: string,
  value: T | null | undefined,
): Record<string, T> => (value == null ? {} : { [name]: value });

const renamedIn = (names: readonly string[]): string[] =>
  names.map((name) => (name === FERMI_ENERGY ? LEVEL : name));

/** `values` with μ in place of E_F, or without either where E_F left the bands empty. */
const withLevel = (
  values: Values,
  level: Level | null,
): Record<string, number> => ({
  ...without(values, FERMI_ENERGY),
  ...given(LEVEL, level?.mu),
});

interface Converter {
  notes: { [K in keyof FermiEnergyNotes]: Set<string> };
  /** Whether anything was filled by E_F. */
  used: () => boolean;
  /** The mode, if `selection` fills its bands by E_F. */
  filled: (modeId: string, selection: Selection) => Described | null;
  /** Null where the bands hold no carriers at 0 K. */
  level: (
    described: Described,
    point: {
      selection: Selection;
      values: Values;
      held: readonly string[];
      bounds?: Bounds | undefined;
    },
  ) => Promise<Level | null>;
}

const createConverter = (modes: ReadonlyMap<string, Described>): Converter => {
  // A session repeats its points in the fit, its start and the runs.
  const known = new Map<string, Promise<Level | null>>();

  return {
    notes: { held: new Set(), bounds: new Set(), empty: new Set() },
    used: () => known.size > 0,
    filled: (modeId, selection) => {
      const found = modes.get(modeId);

      return found === undefined ||
        (found.model === "dpb" &&
          selection.parameterization !== "explicit_fermi_v1")
        ? null
        : found;
    },
    level: ({ model, mode }, { selection, values, held, bounds }) => {
      const chosen = { ...selection, model };
      const parameters = parameterValues(mode, values, chosen);
      const body = {
        model,
        fit_mode: mode.id,
        ...bandInputs(chosen),
        ...twoBandDegeneracy(chosen),
        parameters,
        held: held.filter((name) => name in parameters),
        ...(bounds === undefined ? {} : { bounds }),
      };
      const key = JSON.stringify(body);
      const asked = known.get(key) ?? askLevel(body);
      known.set(key, asked);

      return asked;
    },
  };
};

/**
 * An explicit DPB fit in E_F searched μ at 300 K within the bounds of E_F (`spb_dpb_engine`), so
 * they are those of μ, unless the μ of the file lies past them.
 */
const boundsOfBoth = (
  model: string,
  mu: number,
  bounds: Bounds | null | undefined,
): Bounds | null =>
  model === "dpb" && bounds && bounds.lower <= mu && mu <= bounds.upper
    ? { lower: bounds.lower, upper: bounds.upper }
    : null;

const askLevel = async (
  body: Schema<"FermiEnergyPoint">,
): Promise<Level | null> => {
  try {
    const answer = await unwrap(
      apiClient.POST("/api/fermi-energy/convert", { body }),
    );

    return {
      mu: answer.mu_300_k,
      perFermiEnergy: answer.mu_300_k_per_fermi_energy ?? null,
      bounds:
        answer.bounds ?? boundsOfBoth(body.model, answer.mu_300_k, body.bounds),
    };
  } catch (error) {
    if (error instanceof ApiError && error.code === "no_chemical_potential") {
      return null;
    }

    throw error;
  }
};

/** What a model had on screen last: its own settings where another model is selected. */
const selectionFor = (
  { selection, savedModelSettings }: SessionContent,
  model: string,
): Selection => {
  const own =
    selection.model === model
      ? selection
      : { ...selection, ...savedModelSettings[model], model };

  return model === "tpb" || model === "kpb"
    ? { ...own, bands: compositionBands({ ...own, model }) }
    : own;
};

interface ModeSettings {
  values: Record<string, number>;
  guessed: Record<string, number> | undefined;
  bounds: Record<string, Bounds> | undefined;
  held: string[] | undefined;
}

const noteLosses = (
  notes: Converter["notes"],
  model: string,
  {
    level,
    held,
    bounded,
  }: { level: Level | null; held: boolean; bounded: boolean },
): void => {
  if (level === null) {
    notes.empty.add(model);
  }

  // One level follows from the other, and a hold or bounds carry over, only where E_F alone sets μ.
  if (held && level?.perFermiEnergy == null) {
    notes.held.add(model);
  }

  if (bounded && level?.bounds == null) {
    notes.bounds.add(model);
  }
};

/** What an estimate gave, or a default, stays an estimate, which the next one may replace. */
const convertedGuess = (
  values: Values,
  guessed: Values | undefined,
  level: Level | null,
): Record<string, number> | undefined => {
  const estimated =
    values[FERMI_ENERGY] === undefined ||
    guessed?.[FERMI_ENERGY] === values[FERMI_ENERGY];

  return guessed === undefined && !estimated
    ? undefined
    : withLevel(guessed ?? {}, estimated ? level : null);
};

/** One mode's values, bounds and holds. Its E_F may be the default, which the file leaves out. */
const convertedMode = async (
  converter: Converter,
  content: SessionContent,
  described: Described,
): Promise<ModeSettings> => {
  const { id } = described.mode;
  const selection = selectionFor(content, described.model);
  const values = content.parameters[id] ?? {};
  const bounds = content.customBounds[id];
  const held = content.held[id];
  const level = await converter.level(described, {
    selection,
    values,
    held: heldOf(content.held, described.mode),
    bounds: bounds?.[FERMI_ENERGY],
  });
  noteLosses(converter.notes, described.model, {
    level,
    held: held?.includes(FERMI_ENERGY) === true,
    bounded: bounds !== undefined && FERMI_ENERGY in bounds,
  });

  return {
    values: withLevel(values, level),
    guessed: convertedGuess(values, content.guessedParameters?.[id], level),
    bounds: bounds && {
      ...without(bounds, FERMI_ENERGY),
      ...given(LEVEL, level?.bounds),
    },
    held: held && renamedIn(held),
  };
};

const convertedSettings = async (
  converter: Converter,
  content: SessionContent,
): Promise<SessionContent> => {
  const next = {
    parameters: { ...content.parameters },
    guessedParameters: { ...content.guessedParameters },
    customBounds: { ...content.customBounds },
    held: { ...content.held },
  };
  const shown = content.selection.fitMode;
  const ids = new Set([
    ...Object.keys(content.parameters),
    ...Object.keys(content.customBounds),
    ...Object.keys(content.held),
    // Its curves are on screen even with every value the default.
    ...(shown === null ? [] : [shown]),
  ]);

  for (const id of ids) {
    const described = converter.filled(id, content.selection);

    if (described === null) {
      continue;
    }
    const mode = await convertedMode(converter, content, described);
    next.parameters[id] = mode.values;

    if (mode.guessed !== undefined) {
      next.guessedParameters[id] = mode.guessed;
    }

    if (mode.bounds !== undefined) {
      next.customBounds[id] = mode.bounds;
    }

    if (mode.held !== undefined) {
      next.held[id] = mode.held;
    }
  }

  return { ...content, ...next };
};

const finite = (values: FitResult["parameters"]): Record<string, number> =>
  Object.fromEntries(
    Object.entries(values).filter(
      (entry): entry is [string, number] => entry[1] !== null,
    ),
  );

/** What the data said of E_F holds for μ only where E_F alone sets it. */
const convertedStatus = (
  statuses: NonNullable<FitResult["parameter_status"]>,
  factor: number | null | undefined,
): NonNullable<FitResult["parameter_status"]> => {
  const found = statuses[FERMI_ENERGY];
  const kept = factor != null || found === "held" || found === "fixed";

  return {
    ...without(statuses, FERMI_ENERGY),
    ...given(LEVEL, found && !kept ? ("not_assessed" as const) : found),
  };
};

/** The bounds the fit ran within; without those of μ where E_F's have no counterpart. */
const convertedAccepted = (
  accepted: NonNullable<FitResult["accepted"]>,
  bounds: Bounds | null | undefined,
): NonNullable<FitResult["accepted"]> => ({
  ...accepted,
  ...(accepted.bounds && {
    bounds: {
      ...without(accepted.bounds, FERMI_ENERGY),
      ...given(LEVEL, bounds),
    },
  }),
});

/**
 * A finished fit in μ. E_F becomes what it was, the level at 0 K, with its error; μ gets an error
 * only where it follows from E_F alone, as the file lacks the covariances for more.
 */
const convertedResult = (result: FitResult, level: Level | null): FitResult => {
  const error = result.parameter_errors[FERMI_ENERGY];
  const factor = level?.perFermiEnergy;
  // E_F at its bound says so of μ only where the bound carries over.
  const boundCarriesOver = factor != null || level?.bounds != null;

  return {
    ...result,
    parameters: {
      ...without(result.parameters, FERMI_ENERGY),
      [LEVEL]: level?.mu ?? null,
    },
    parameter_errors: {
      ...without(result.parameter_errors, FERMI_ENERGY),
      ...given(LEVEL_AT_0_K, error),
      ...given(LEVEL, error && factor ? error * factor : null),
    },
    at_bounds: boundCarriesOver
      ? renamedIn(result.at_bounds)
      : result.at_bounds.filter((name) => name !== FERMI_ENERGY),
    ...(result.held && { held: renamedIn(result.held) }),
    ...(result.parameter_status && {
      parameter_status: convertedStatus(result.parameter_status, factor),
    }),
    ...(result.accepted && {
      accepted: convertedAccepted(result.accepted, level?.bounds),
    }),
    ...given(LEVEL_AT_0_K, result.parameters[FERMI_ENERGY]),
  };
};

interface FitPoint {
  selection: Selection;
  start: Values | null;
  result: FitResult;
  held: readonly string[];
}

const convertedPoint = async (
  converter: Converter,
  described: Described,
  { selection, start, result, held }: FitPoint,
) => {
  const at = (values: Values, bounds?: Bounds) =>
    converter.level(described, { selection, values, held, bounds });
  const found = finite(result.parameters);

  return {
    start: start && withLevel(start, await at(start)),
    result: convertedResult(
      result,
      found[FERMI_ENERGY] === undefined
        ? null
        : await at(
            { ...start, ...found },
            result.accepted?.bounds?.[FERMI_ENERGY],
          ),
    ),
  };
};

const convertedRequest = (
  request: Schema<"FitApiRequest">,
  start: Record<string, number> | null,
  bounds: Bounds | undefined,
): Schema<"FitApiRequest"> => ({
  ...request,
  ...(request.parameterization === "explicit_fermi_v1"
    ? { parameterization: "explicit_potential_v1" as const }
    : {}),
  start: start ?? without(request.start, FERMI_ENERGY),
  ...(request.bounds === undefined
    ? {}
    : {
        // Without its own bounds, those of μ are the default ones.
        bounds: {
          ...without(without(request.bounds, FERMI_ENERGY), LEVEL),
          ...given(LEVEL, bounds),
        },
      }),
  ...(request.held === undefined
    ? {}
    : { held: renamedIn(request.held).sort() }),
});

/** A fit that has μ already: only the bounds of its request follow those of the settings. */
const fitOfToday = (
  fit: SessionContent["fit"],
  bounds: Bounds | undefined,
): SessionContent["fit"] =>
  fit?.request && LEVEL in fit.request.start
    ? {
        ...fit,
        request: convertedRequest(fit.request, fit.request.start, bounds),
      }
    : fit;

/** `settings` is the session with its settings converted, whose bounds the request takes. */
const convertedFit = async (
  converter: Converter,
  content: SessionContent,
  settings: SessionContent,
): Promise<Pick<SessionContent, "fit" | "fitStart">> => {
  const { selection, fit, fitStart } = content;
  const id = fit?.request?.fit_mode ?? selection.fitMode;
  const described = id === null ? null : converter.filled(id, selection);
  const bounds = settings.customBounds[id ?? ""]?.[LEVEL];

  if (described === null) {
    return { fitStart, fit: fitOfToday(fit, bounds) };
  }
  const held = heldOf(content.held, described.mode);
  const start = fitStart.values;
  const converted =
    start &&
    withLevel(
      start,
      await converter.level(described, { selection, values: start, held }),
    );

  if (fit === null) {
    return { fitStart: { ...fitStart, values: converted }, fit };
  }
  const point = await convertedPoint(converter, described, {
    selection,
    start: fit.request?.start ?? start,
    result: fit.result,
    held,
  });

  return {
    fitStart: { ...fitStart, values: converted },
    fit: {
      result: point.result,
      request:
        fit.request && convertedRequest(fit.request, point.start, bounds),
    },
  };
};

const convertedRun = async (
  converter: Converter,
  run: FitRun,
): Promise<FitRun> => {
  const { selection } = run;
  const described =
    selection.fitMode === null
      ? null
      : converter.filled(selection.fitMode, selection);

  if (described === null) {
    return run;
  }
  // The run names the holds its user changed; its answer also those of the mode, as E_K's.
  const held = run.result.held ?? run.held;
  const settings = await converter.level(described, {
    selection,
    values: run.parameters,
    held,
    bounds: run.customBounds[FERMI_ENERGY],
  });
  const point = await convertedPoint(converter, described, {
    selection,
    start: run.start,
    result: run.result,
    held,
  });

  return {
    ...run,
    ...point,
    selection: withoutFermiEnergy(selection),
    parameters: withLevel(run.parameters, settings),
    customBounds: {
      ...without(run.customBounds, FERMI_ENERGY),
      ...given(LEVEL, settings?.bounds),
    },
    held: renamedIn(run.held),
  };
};

const withoutFermiEnergy = (selection: Selection): Selection =>
  selection.parameterization === "explicit_fermi_v1"
    ? { ...selection, parameterization: "explicit_potential_v1" }
    : selection;

/** The numbers as they were, without the measurements, which the session keeps anyway. */
const originalNumbers = ({
  version,
  saved,
  appVersion,
  content,
}: SessionFile): string =>
  JSON.stringify({
    version,
    saved,
    appVersion,
    selection: content.selection,
    parameters: content.parameters,
    guessedParameters: content.guessedParameters,
    customBounds: content.customBounds,
    held: content.held,
    fitStart: content.fitStart,
    fit: content.fit && {
      start: content.fit.request?.start,
      bounds: content.fit.request?.bounds,
      held: content.fit.request?.held,
      parameters: content.fit.result.parameters,
      parameter_errors: content.fit.result.parameter_errors,
      at_bounds: content.fit.result.at_bounds,
    },
    runs: content.runs?.map((run) => ({
      number: run.number,
      parameters: run.parameters,
      start: run.start,
      customBounds: run.customBounds,
      held: run.held,
      result: run.result.parameters,
      parameter_errors: run.result.parameter_errors,
      at_bounds: run.result.at_bounds,
    })),
  });

/** The session with μ at 300 K in place of E_F everywhere. Files of version 6 have none. */
export const withoutFermiEnergies = async (
  session: SessionFile,
): Promise<ConvertedContent> => {
  const { content } = session;

  if (session.version >= 6) {
    return { content, notes: null };
  }
  const converter = createConverter(await describedModes());
  const settings = await convertedSettings(converter, content);
  const fit = await convertedFit(converter, content, settings);
  const runs: FitRun[] = [];
  for (const run of content.runs ?? []) {
    runs.push(await convertedRun(converter, run));
  }
  const { notes } = converter;
  const used = converter.used();

  return {
    content: {
      ...settings,
      ...fit,
      ...(content.runs === undefined ? {} : { runs }),
      selection: {
        ...withoutFermiEnergy(content.selection),
        ...(used ? { fermiEnergySource: originalNumbers(session) } : {}),
      },
    },
    notes: used
      ? {
          held: [...notes.held],
          bounds: [...notes.bounds],
          empty: [...notes.empty],
        }
      : null,
  };
};
