import {
  hasValidValleys,
  isComposition,
  isExplicitDpb,
  isKaneParabolic,
  MAX_OFFSET_SLOPE_EV_PER_K,
  type ModelSettings,
  type Selection,
} from "@entities/fit-model/@x/session";
import type {
  DataMode,
  SessionData,
  SingleFile,
} from "@entities/measurement/@x/session";
import { QUANTITIES, type Quantity, type Schema } from "@shared/api";
import { sha256Hex } from "@shared/lib/sha256";

import {
  type ChartTab,
  type FitRun,
  MAX_RUNS,
  type RestoredSession,
  type SessionState,
} from "./store";

/**
 * Nothing is stored on the server: the user keeps this file. Loading it gives the same session
 * back, and a fit it holds is shown as it was, never run again by a newer model. Versions 1 and 2
 * remain readable. Version 4 marks explicit DPB sessions with user B inputs, so older clients
 * reject them rather than reinterpret their physical inputs. Version 5 marks bands filled by μ at
 * 300 K, which older clients do not know.
 */
const SESSION_FORMAT = "seeband-session";
// Version 3 is reserved for composition sessions.
export const SESSION_VERSION = 5;
/** Room for three 2 MB data files, their tables and a fit, in bytes and characters alike. */
export const MAX_SESSION_BYTES = 50_000_000;
/** The most points of one quantity, far above the API's own limit, so a file cannot freeze the page. */
const MAX_POINTS = 1_000_000;

type SavedSingleFile = Pick<SingleFile, "name" | "text" | "mapping" | "table">;

export interface SessionContent {
  /** Explicit user B semantics; absent in historical v1/v2 files. */
  ionizedBInputs?: boolean;
  /** S-only B, G, C and D are user inputs; absent in files saved before they were. */
  sOnlyWeightInputs?: boolean;
  dataMode: DataMode;
  data: Partial<Record<Quantity, SessionData>>;
  otherSource: {
    data: Partial<Record<Quantity, SessionData>>;
    singleFile: SavedSingleFile | null;
  } | null;
  singleFile: SavedSingleFile | null;
  selection: Selection;
  parameters: SessionState["parameters"];
  guessedParameters?: SessionState["guessedParameters"];
  customBounds: SessionState["customBounds"];
  held: SessionState["held"];
  interpolation: { enabled: boolean };
  chartPanels: readonly ChartTab[];
  savedModelSettings: Record<string, ModelSettings>;
  fitStart: {
    values: Record<string, number> | null;
    net: Schema<"NetRange"> | null;
    numerical: boolean;
  };
  fit: {
    request: Schema<"FitApiRequest"> | null;
    result: Schema<"FitResponse">;
  } | null;
  runs?: readonly FitRun[];
}

/** Version 3 holds three bands by composition; versions 2 and 4 require explicit DPB identity. */
export interface SessionFile {
  format: typeof SESSION_FORMAT;
  version: 1 | 2 | 3 | 4 | 5;
  saved: string;
  appVersion: string;
  apiVersion: string | null;
  /** SHA-256 hex of `content` as sorted-key JSON: catches accidental damage, proves nothing. */
  checksum: string;
  content: SessionContent;
}

export type SessionFileProblem =
  | "too_large"
  | "not_json"
  | "not_a_session"
  | "newer_version"
  | "invalid"
  | "checksum";

export const canonical = (value: unknown): string => {
  if (Array.isArray(value)) {
    return `[${value.map(canonical).join(",")}]`;
  }

  if (typeof value === "object" && value !== null) {
    const entries = Object.entries(value)
      .filter(([, item]) => item !== undefined)
      .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
      .map(([key, item]) => `${JSON.stringify(key)}:${canonical(item)}`);

    return `{${entries.join(",")}}`;
  }

  return JSON.stringify(value);
};

export const checksum = (content: SessionContent): Promise<string> =>
  sha256Hex(new TextEncoder().encode(canonical(content)));

const savedSingleFile = (file: SingleFile | null): SavedSingleFile | null =>
  file === null
    ? null
    : {
        name: file.name,
        text: file.text,
        mapping: file.mapping,
        table: file.table,
      };

export const sessionFile = async (
  state: SessionState,
  versions: { appVersion: string; apiVersion: string | null; saved: string },
  fitRequestOf: (state: SessionState) => Schema<"FitApiRequest"> | null,
): Promise<SessionFile> => {
  const file = uncheckedSessionFile(state, versions, fitRequestOf);

  return { ...file, checksum: await checksum(file.content) };
};

type FitResult = Extract<SessionState["fit"], { status: "done" }>["result"];

const savedFitRequest = (
  state: SessionState,
  done: FitResult | null,
  fitRequestOf: (state: SessionState) => Schema<"FitApiRequest"> | null,
): Schema<"FitApiRequest"> | null => {
  const kept =
    done !== null && state.restored?.result === done
      ? state.restored.request
      : undefined;

  if (kept !== undefined) {
    return kept;
  }

  return done === null ||
    state.fitStartValues === null ||
    state.selection.fitMode === null
    ? null
    : fitRequestOf({
        ...state,
        parameters: {
          ...state.parameters,
          [state.selection.fitMode]: state.fitStartValues,
        },
      });
};

const savedContent = (
  state: SessionState,
  done: FitResult | null,
  request: Schema<"FitApiRequest"> | null,
): SessionContent => ({
  // Three bands come from this build, so DPB inputs they keep for a way back are of it too.
  ...(state.selection.parameterization === undefined &&
  !isComposition(state.selection)
    ? {}
    : { ionizedBInputs: true }),
  sOnlyWeightInputs: true,
  dataMode: state.dataMode,
  data: state.data,
  otherSource:
    state.otherSource === null
      ? null
      : {
          data: state.otherSource.data,
          singleFile: savedSingleFile(state.otherSource.singleFile),
        },
  singleFile: savedSingleFile(state.singleFile),
  selection: state.selection,
  parameters: state.parameters,
  guessedParameters: state.guessedParameters,
  customBounds: state.customBounds,
  held: state.held,
  interpolation: { enabled: state.interpolation.enabled },
  chartPanels: state.chartPanels,
  savedModelSettings: state.savedModelSettings,
  fitStart: {
    values: state.fitStartValues,
    net: state.fitStartNet,
    numerical: state.fitStartNumerical,
  },
  fit: done === null ? null : { request, result: done },
  ...(state.runs.length === 0
    ? {}
    : {
        runs: state.runs.map((run) => ({
          ...run,
          interpolation: { ...run.interpolation, loading: false },
        })),
      }),
});

const savedVersion = (
  selection: SessionState["selection"],
): SessionFile["version"] =>
  isComposition(selection)
    ? 3
    : selection.parameterization === "explicit_potential_v1"
      ? 5
      : selection.parameterization !== undefined
        ? 4
        : 1;

/** Without the async checksum, as a page about to go must write the tab's copy at once. */
export const uncheckedSessionFile = (
  state: SessionState,
  versions: { appVersion: string; apiVersion: string | null; saved: string },
  fitRequestOf: (state: SessionState) => Schema<"FitApiRequest"> | null,
): SessionFile => {
  const done = state.fit.status === "done" ? state.fit.result : null;
  const request = savedFitRequest(state, done, fitRequestOf);

  return {
    format: SESSION_FORMAT,
    version: savedVersion(state.selection),
    saved: versions.saved,
    appVersion: versions.appVersion,
    apiVersion: versions.apiVersion,
    checksum: "",
    content: savedContent(state, done, request),
  };
};

// The checks below follow the types the app reads, so that nothing in a file it accepts can make
// a screen fail later. Numbers must be finite: JSON can spell 1e999, which reads as Infinity.

type Check = (value: unknown) => boolean;

const isObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const isNumber: Check = (value) =>
  typeof value === "number" && Number.isFinite(value);
const isString: Check = (value) => typeof value === "string";
const isBoolean: Check = (value) => typeof value === "boolean";
const isInteger: Check = (value) => Number.isInteger(value);
const orNull =
  (check: Check): Check =>
  (value) =>
    value === null || check(value);
const optional =
  (check: Check): Check =>
  (value) =>
    value === undefined || check(value);
const arrayOf =
  (check: Check, max = Number.POSITIVE_INFINITY): Check =>
  (value) =>
    Array.isArray(value) && value.length <= max && value.every(check);
const recordOf =
  (check: Check): Check =>
  (value) =>
    isObject(value) && Object.values(value).every(check);
const shape =
  (fields: Record<string, Check>): Check =>
  (value) =>
    isObject(value) &&
    Object.entries(fields).every(([key, check]) => check(value[key]));
const oneOf =
  (...allowed: readonly unknown[]): Check =>
  (value) =>
    allowed.includes(value);

const ROLES = ["temperature", "seebeck", "resistivity", "conductivity", "hall"];
const isQuantity = oneOf(...QUANTITIES);

const isColumn = shape({
  column: isInteger,
  role: oneOf(...ROLES),
  unit: optional(orNull(isString)),
  unit_source: optional(orNull(oneOf("chosen", "header", "default"))),
});

const isIssue = shape({ code: isString });

const isMeasurement: Check = (value) =>
  shape({
    temperature_k: arrayOf(isNumber, MAX_POINTS),
    values: arrayOf(isNumber, MAX_POINTS),
    points: isInteger,
    min_temperature_k: isNumber,
    max_temperature_k: isNumber,
    loaded_as: optional(oneOf(...QUANTITIES, "conductivity")),
  })(value) &&
  isObject(value) &&
  (value.temperature_k as unknown[]).length ===
    (value.values as unknown[]).length;

const isSessionData = shape({
  measurement: isMeasurement,
  source: (value) =>
    shape({ kind: oneOf("file"), name: isString })(value) ||
    shape({ kind: oneOf("demo"), messageKey: isString })(value),
  extrapolated: isBoolean,
  text: isString,
  mapping: optional(arrayOf(isColumn)),
  readAs: optional(arrayOf(isColumn)),
  unitDoubts: optional(
    arrayOf(
      shape({
        code: oneOf("implausible_magnitude", "unit_assumed"),
        direction: optional(orNull(oneOf("above", "below"))),
      }),
    ),
  ),
  firstRow: optional(
    shape({ written: arrayOf(isString), si: arrayOf(orNull(isNumber)) }),
  ),
  unitConfirmed: optional(isBoolean),
  signFlipped: optional(isBoolean),
});

const isData: Check = (value) =>
  isObject(value) &&
  Object.entries(value).every(
    ([quantity, entry]) => isQuantity(quantity) && isSessionData(entry),
  );

const isTable = shape({
  headers: optional(orNull(arrayOf(isString))),
  column_count: isInteger,
  row_count: isInteger,
  preview: arrayOf(arrayOf(isNumber)),
  preview_text: optional(arrayOf(arrayOf(isString))),
  preview_si: arrayOf(arrayOf(orNull(isNumber))),
  mapping: arrayOf(isColumn),
  measurements: recordOf(isMeasurement),
  errors: arrayOf(isIssue),
  warnings: arrayOf(isIssue),
  warnings_omitted: isInteger,
  interpolated: isObject,
  interpolation_failed: arrayOf(isQuantity),
  interpolation_failure_reasons: isObject,
});

const isSingleFile = orNull(
  shape({
    name: isString,
    text: isString,
    mapping: arrayOf(isColumn),
    table: orNull(isTable),
  }),
);

const isSelection = shape({
  parameterization: optional(
    oneOf("explicit_density_v1", "explicit_fermi_v1", "explicit_potential_v1"),
  ),
  bandOffsetSlopeEvPerK: optional(
    (value) =>
      isNumber(value) && Math.abs(value as number) <= MAX_OFFSET_SLOPE_EV_PER_K,
  ),
  bands: optional(
    arrayOf(
      shape({
        type: oneOf("vb", "cb"),
        valleys: isNumber,
        shape: optional(oneOf("parabolic", "kane")),
      }),
    ),
  ),
  carrierType: optional(oneOf("p", "n")),
  bandConfiguration: optional(oneOf("vb_vb", "vb_cb", "cb_cb")),
  netElectronDensityPerM3: optional(isNumber),
  fitAbsoluteMass: optional(isBoolean),
  legacySource: optional(isString),
  // Files saved before the legacy method was removed may name a method.
  algorithm: optional(
    oneOf(
      "verified-sequential-v2",
      "legacy-sequential-v1",
      "joint-least-squares-v1",
      "fit-engine-v1",
    ),
  ),
  model: orNull(isString),
  fitMode: orNull(isString),
  scattering: orNull(isString),
  band1Degeneracy: isNumber,
  band2Degeneracy: isNumber,
  minTemperatureK: orNull(isNumber),
  maxTemperatureK: orNull(isNumber),
});

const isResult = shape({
  parameters: recordOf(orNull(isNumber)),
  status: oneOf(
    "converged",
    "iteration_limit",
    "stopped",
    "failed",
    "stalled",
    "not_determined",
    "budget_reached",
  ),
  core_version: optional(isString),
  iterations: optional(orNull(isInteger)),
  message: optional(orNull(isString)),
  parameter_errors: recordOf(isNumber),
  at_bounds: arrayOf(isString),
  known_issues: arrayOf(isString),
  // The app reads neither, or not without a fallback, and an older server sent neither.
  held: optional(arrayOf(isString)),
  algorithm: optional(
    oneOf(
      "verified-sequential-v2",
      "legacy-sequential-v1",
      "joint-least-squares-v1",
      "fit-engine-v1",
    ),
  ),
  diagnostics: optional(orNull(isObject)),
  parameter_status: optional(recordOf(isString)),
  uncertainty: optional(oneOf("not_assessed")),
  last_changes: optional(recordOf(orNull(isNumber))),
});

const isRequest = shape({
  model: isString,
  fit_mode: isString,
  start: recordOf(isNumber),
  min_temperature_k: isNumber,
  max_temperature_k: isNumber,
  measurements: recordOf(
    shape({
      temperature_k: arrayOf(isNumber, MAX_POINTS),
      values: arrayOf(isNumber, MAX_POINTS),
    }),
  ),
});

const isInterpolated = shape({
  temperature_k: arrayOf(isNumber, MAX_POINTS),
  values: arrayOf(orNull(isNumber), MAX_POINTS),
  extrapolated: isBoolean,
  range_limited: isBoolean,
  measured_points_in_range: isInteger,
  underdetermined: isBoolean,
});

const isRun = shape({
  number: isInteger,
  finishedAt: isString,
  selection: isSelection,
  parameters: recordOf(isNumber),
  start: orNull(recordOf(isNumber)),
  customBounds: recordOf(shape({ lower: isNumber, upper: isNumber })),
  held: arrayOf(isString),
  data: isData,
  interpolation: shape({
    enabled: isBoolean,
    values: (value) =>
      isObject(value) &&
      Object.entries(value).every(
        ([quantity, entry]) => isQuantity(quantity) && isInterpolated(entry),
      ),
    failed: arrayOf(isQuantity),
    failure: orNull(isString),
    failureReasons: optional(isObject),
  }),
  result: isResult,
});

const isContent = shape({
  ionizedBInputs: optional(isBoolean),
  sOnlyWeightInputs: optional(isBoolean),
  dataMode: oneOf("separate", "single"),
  data: isData,
  otherSource: orNull(shape({ data: isData, singleFile: isSingleFile })),
  singleFile: isSingleFile,
  selection: isSelection,
  parameters: recordOf(recordOf(isNumber)),
  guessedParameters: optional(recordOf(recordOf(isNumber))),
  customBounds: recordOf(recordOf(shape({ lower: isNumber, upper: isNumber }))),
  held: recordOf(arrayOf(isString)),
  interpolation: shape({ enabled: isBoolean }),
  chartPanels: arrayOf(isString),
  savedModelSettings: recordOf(
    shape({
      fitMode: orNull(isString),
      scattering: orNull(isString),
      band1Degeneracy: isNumber,
      band2Degeneracy: isNumber,
    }),
  ),
  fitStart: shape({
    values: orNull(recordOf(isNumber)),
    net: orNull(
      shape({ min_temperature_k: isNumber, max_temperature_k: isNumber }),
    ),
    numerical: isBoolean,
  }),
  fit: orNull(shape({ request: orNull(isRequest), result: isResult })),
  runs: optional(arrayOf(isRun, MAX_RUNS)),
});

const isSessionFile = shape({
  saved: isString,
  appVersion: isString,
  apiVersion: orNull(isString),
  checksum: isString,
  content: isContent,
});

interface ReadProblem {
  problem: SessionFileProblem;
}

/** The file's frame: its size, JSON, format, version and the types of every field. */
const parsedSessionFile = (
  text: string,
): { session: SessionFile } | ReadProblem => {
  if (text.length > MAX_SESSION_BYTES) {
    return { problem: "too_large" };
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    return { problem: "not_json" };
  }

  if (!isObject(parsed) || parsed.format !== SESSION_FORMAT) {
    return { problem: "not_a_session" };
  }
  const file = parsed;

  if (!isInteger(file.version)) {
    return { problem: "invalid" };
  }

  if ((file.version as number) > SESSION_VERSION) {
    return { problem: "newer_version" };
  }

  if (![1, 2, 3, 4, 5].includes(file.version as number)) {
    return { problem: "invalid" };
  }

  if (!isSessionFile(file)) {
    return { problem: "invalid" };
  }

  return { session: file as unknown as SessionFile };
};

/** Explicit DPB names its band configuration, its density when it fits one, and whole N. */
const explicitSelectionValid = (selected: Selection): boolean =>
  selected.bandConfiguration !== undefined &&
  !(
    selected.parameterization === "explicit_density_v1" &&
    selected.netElectronDensityPerM3 === undefined
  ) &&
  selected.band1Degeneracy > 0 &&
  selected.band2Degeneracy > 0 &&
  Number.isInteger(selected.band1Degeneracy) &&
  Number.isInteger(selected.band2Degeneracy);

const explicitVersionAgrees = (
  version: SessionFile["version"],
  selected: Selection,
): boolean => {
  const explicit = selected.parameterization !== undefined;

  if (version === 5) {
    return selected.parameterization === "explicit_potential_v1";
  }

  return !(
    (version === 1 && explicit) ||
    ((version === 2 || version === 4) &&
      ((selected.model === "dpb" && !explicit) ||
        selected.parameterization === "explicit_potential_v1"))
  );
};

/** What each version may hold: ionized B inputs from 3 on, explicit DPB in 2, 4 and 5 only. */
const versionAgrees = (session: SessionFile): boolean => {
  if (session.version >= 3 !== (session.content.ionizedBInputs === true)) {
    return false;
  }
  const selected = session.content.selection;

  if (!threeBandsAgree(session)) {
    return false;
  }
  const explicit = selected.parameterization !== undefined;

  if (!explicitVersionAgrees(session.version, selected)) {
    return false;
  }

  return !explicit || explicitSelectionValid(selected);
};

export const readSessionFile = async (
  text: string,
  // The tab's own copy has no checksum: the app wrote it, and checks every field as for a file.
  { verifyChecksum = true }: { verifyChecksum?: boolean } = {},
): Promise<{ session: SessionFile } | ReadProblem> => {
  const read = parsedSessionFile(text);

  if ("problem" in read) {
    return read;
  }
  const { session } = read;

  if (!versionAgrees(session)) {
    return { problem: "invalid" };
  }

  if (
    verifyChecksum &&
    (await checksum(session.content)) !== session.checksum
  ) {
    return { problem: "checksum" };
  }

  return { session };
};

type FitOfFile = SessionContent["fit"];

/** SPB, SKB and explicit DPB may also be fit by the shared engine; the joint method was TPB's only. */
const twoBandMethodsAllowed = (
  selection: Selection,
  algorithm: string | undefined,
  fit: FitOfFile,
): boolean => {
  const engine =
    selection.model === "spb" ||
    selection.model === "skb" ||
    isExplicitDpb(selection);
  const allowed = (method: string | null | undefined) =>
    method !== "joint-least-squares-v1" &&
    (engine || method !== "fit-engine-v1");

  return allowed(algorithm) && allowed(fit?.result.algorithm);
};

const compositionShapesValid = (selection: Selection): boolean => {
  const kane = isKaneParabolic(selection);
  const shapes = (selection.bands ?? []).map(
    (band) => band.shape ?? "parabolic",
  );

  return (
    selection.bands?.length === (kane ? 2 : 3) &&
    (kane
      ? shapes.filter((shape) => shape === "kane").length === 1
      : shapes.every((shape) => shape === "parabolic"))
  );
};

const compositionFitAgrees = (
  selection: Selection,
  algorithm: string | undefined,
  fit: FitOfFile,
): boolean => {
  const request = fit?.request;

  return (
    (algorithm == null || isThreeBandAlgorithm(algorithm)) &&
    (fit == null ||
      fit.result.algorithm == null ||
      isThreeBandAlgorithm(fit.result.algorithm)) &&
    (request == null ||
      (request.model === selection.model &&
        request.parameterization === "band_composition_v1" &&
        JSON.stringify(request.bands) === JSON.stringify(selection.bands)))
  );
};

/** Only version 3 holds a band composition, with valid valley counts and a fit of those bands. */
const threeBandsAgree = (session: SessionFile): boolean => {
  const { selection, fit } = session.content;
  // Older files name the method with the selection.
  const { algorithm } = selection as { algorithm?: string };
  const composition = isComposition(selection);

  if ((session.version === 3) !== composition) {
    return false;
  }

  if (!composition) {
    return twoBandMethodsAllowed(selection, algorithm, fit);
  }

  return (
    compositionShapesValid(selection) &&
    hasValidValleys(selection) &&
    compositionFitAgrees(selection, algorithm, fit)
  );
};

/** Three bands were fit by joint least squares before the shared engine replaced it. */
const isThreeBandAlgorithm = (algorithm: string | null | undefined): boolean =>
  algorithm === "joint-least-squares-v1" || algorithm === "fit-engine-v1";

/**
 * Runs fitted to the data still loaded, to those of the other way of loading, or to the same data
 * as each other, share one object again, as they did before the file was written: what keeps the
 * tab's copy (`widgets/app-shell`) finds them by identity, and writes each set once.
 */
const sharedRunData = (content: SessionContent): SessionContent["runs"] => {
  if (content.runs === undefined || content.runs.length === 0) {
    return content.runs;
  }
  const byText = new Map<string, SessionContent["data"]>([
    [JSON.stringify(content.data), content.data],
  ]);
  const other = content.otherSource?.data;

  if (other !== undefined && !byText.has(JSON.stringify(other))) {
    byText.set(JSON.stringify(other), other);
  }

  return content.runs.map((run) => {
    const text = JSON.stringify(run.data);
    const known = byText.get(text);

    if (known === undefined) {
      byText.set(text, run.data);

      return run;
    }

    return { ...run, data: known };
  });
};

export const restoredSession = (content: SessionContent): RestoredSession => {
  const compatible = historicalIonizedControls(content);
  // A fit by the removed legacy method, or by a server too old to name its method, cannot be
  // run again, so the session opens with its values and without that result. Three bands are
  // checked to have the joint method when the file is read.
  const algorithm = content.fit?.result.algorithm;
  const fit =
    algorithm === "verified-sequential-v2" || isThreeBandAlgorithm(algorithm)
      ? content.fit
      : null;

  return {
    dataMode: content.dataMode,
    data: content.data,
    singleFile: content.singleFile,
    otherSource: content.otherSource,
    chartPanels: content.chartPanels,
    savedModelSettings: content.savedModelSettings,
    selection: currentSelection(content.selection),
    parameters: compatible.parameters,
    guessedParameters: content.guessedParameters ?? {},
    customBounds: compatible.customBounds,
    held: content.held,
    interpolationEnabled: content.interpolation.enabled,
    fitStart: content.fitStart,
    result: fit?.result ?? null,
    request: fit?.request ?? null,
    runs: (sharedRunData(content) ?? []).map((run) => ({
      ...run,
      selection: currentSelection(run.selection),
      interpolation: { ...run.interpolation, loading: false },
    })),
  };
};

export const currentSelection = (selection: Selection): Selection => {
  const current: Selection & { algorithm?: string } = { ...selection };
  delete current.algorithm;

  return current;
};

export const historicalIonizedControls = (
  content: SessionContent,
  explicitDpb = content.selection.parameterization !== undefined,
) => {
  const controls = historicalBandWeights(content, explicitDpb);

  return {
    ...controls,
    parameters: historicalSOnlyWeights(content, controls.parameters),
  };
};

// Before S-only took B, G, C and D as inputs it used 1, 1, 0 and 0 (B as given for ionized), so
// an older file opens with those values and its S-only curves stay as they were.
const historicalSOnlyWeights = (
  content: SessionContent,
  parameters: SessionContent["parameters"],
): SessionContent["parameters"] => {
  const saved = parameters.dpb_s;

  if (content.sOnlyWeightInputs === true || saved === undefined) {
    return parameters;
  }
  const scattering =
    content.selection.model === "dpb"
      ? content.selection.scattering
      : content.savedModelSettings.dpb?.scattering;
  const before: Record<string, number> = { G: 1, C: 0, D: 0 };

  if (scattering !== "ionized") {
    before.B = 1;
  }
  const reset = Object.fromEntries(
    Object.entries(before).filter(([name]) => saved[name] !== undefined),
  );

  return Object.keys(reset).length === 0
    ? parameters
    : { ...parameters, dpb_s: { ...saved, ...reset } };
};

const dpbScattering = (content: SessionContent): string | null | undefined =>
  content.selection.model === "dpb"
    ? content.selection.scattering
    : content.savedModelSettings.dpb?.scattering;

// Before v4 the B of every scattering had the bounds 0.9-1.1. Explicit DPB with ionized
// impurities now offers 0-10000 by default, so an older explicit session keeps its old bounds
// whatever its scattering is now, as it would get them if switched to ionized later.
const oldWeightBounds = (
  content: SessionContent,
): SessionContent["customBounds"] => {
  const customBounds = { ...content.customBounds };
  for (const mode of ["dpb_s_rho", "dpb_s_rho_rh"]) {
    customBounds[mode] = {
      ...customBounds[mode],
      B: customBounds[mode]?.B ??
        (content.fit?.request?.fit_mode === mode
          ? content.fit.request.bounds?.B
          : undefined) ?? { lower: 0.9, upper: 1.1 },
    };
  }

  return customBounds;
};

const historicalBandWeights = (
  content: SessionContent,
  explicitDpb: boolean,
) => {
  const scattering = dpbScattering(content);

  if (content.ionizedBInputs === true) {
    return {
      parameters: content.parameters,
      customBounds: content.customBounds,
    };
  }
  const ionized = scattering === "ionized";
  const parameters =
    ionized ||
    (scattering !== "acPhDis" && content.parameters.dpb_s?.B !== undefined)
      ? { ...content.parameters, dpb_s: { ...content.parameters.dpb_s, B: 1 } }
      : content.parameters;

  // Signed-mass sessions keep their original request until explicitly converted.
  if (!ionized && !explicitDpb) {
    return { parameters, customBounds: content.customBounds };
  }

  return { parameters, customBounds: oldWeightBounds(content) };
};
