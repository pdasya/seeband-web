import type { components } from "@seeband/api-client";
import { create } from "zustand";

import type { FitEvent } from "@/api/fitStream";
import type { UnitDoubtIssue } from "@/data/units";
import type { FitModeDescription } from "@/model/selection";
import { type CompositionBand } from "@/model/composition";
import { bestSoFar } from "@/session/bestSoFar";
import { carriedNames, carryParameters } from "@/session/carry";

type Schemas = components["schemas"];

/** A conductivity loads as the resistivity ρ = 1/σ, so it is not a fit quantity. */
export type Quantity = Schemas["FitStageResponse"]["quantity"];
export type LoadedQuantity = NonNullable<Schemas["ParseRequest"]["expected"]>;
export const QUANTITIES: readonly Quantity[] = [
  "seebeck",
  "resistivity",
  "hall",
];
export const LOADED_QUANTITIES: readonly LoadedQuantity[] = [
  "seebeck",
  "resistivity",
  "conductivity",
  "hall",
];

export function quantityOf(loaded: LoadedQuantity): Quantity {
  return loaded === "conductivity" ? "resistivity" : loaded;
}

export function loadedAs(
  quantity: Quantity,
  data: Pick<SessionData, "measurement"> | undefined,
): LoadedQuantity {
  return data?.measurement.loaded_as ?? quantity;
}
export type ParsedTable = Schemas["ParseResponse"];
export type ColumnRole = Schemas["ColumnRole"];
export type ColumnRead = Schemas["ColumnRead"];
export type ModelSettings = Pick<
  Selection,
  "fitMode" | "scattering" | "band1Degeneracy" | "band2Degeneracy"
>;
export type Measurement = Schemas["MeasurementResponse"];
export type FitBounds = Schemas["BoundsInput"];
export type FitResult = Schemas["FitResponse"];
export type FitFailure = Schemas["ErrorResponse"];

/** Demo data keep their label, as it must show wherever they appear. */
export type DataSource =
  { kind: "file"; name: string } | { kind: "demo"; messageKey: string };

export interface SessionData {
  measurement: Measurement;
  source: DataSource;
  extrapolated: boolean;
  /** In memory only; interpolating sends it again. */
  text: string;
  mapping?: readonly ColumnRole[] | undefined;
  readAs?: readonly ColumnRead[] | undefined;
  unitDoubts?: readonly UnitDoubtIssue[] | undefined;
  firstRow?: FirstRow | undefined;
  unitConfirmed?: boolean | undefined;
  /** R_H files may hold |R_H| or another sign convention; the file's text keeps the original. */
  signFlipped?: boolean | undefined;
}

export function hasOpenUnitDoubt(
  entry: Pick<SessionData, "unitDoubts" | "unitConfirmed"> | undefined,
): boolean {
  return (entry?.unitDoubts?.length ?? 0) > 0 && entry?.unitConfirmed !== true;
}

export interface FirstRow {
  written: readonly string[];
  si: readonly (number | null)[];
}

export function writtenRow(
  table: ParsedTable,
  row: number,
): readonly string[] | undefined {
  const texts: ParsedTable["preview_text"] | undefined = table.preview_text;
  return texts?.[row] ?? table.preview[row]?.map(String);
}

export function firstRowOf(table: ParsedTable): FirstRow | undefined {
  const written = writtenRow(table, 0);
  const si = table.preview_si[0];
  return written === undefined || si === undefined
    ? undefined
    : { written, si };
}

export type InterpolatedQuantities = Partial<
  Record<Quantity, Schemas["InterpolatedResponse"]>
>;

export type InterpolationFailureReason =
  Schemas["ParseResponse"]["interpolation_failure_reasons"][string];

export interface InterpolationState {
  enabled: boolean;
  loading: boolean;
  values: InterpolatedQuantities;
  failed: readonly Quantity[];
  failureReasons?: Partial<Record<Quantity, InterpolationFailureReason>>;
  failure: string | null;
}

export interface FitData {
  temperature_k: readonly number[];
  values: readonly number[];
  extrapolated: boolean;
}

export type DataMode = "separate" | "single";

export type ChartTab =
  | Quantity
  | "conductivity"
  | "chemical_potential"
  | "thermal_conductivity"
  | "bipolar_thermal_conductivity"
  | "lorenz_number"
  | "bands"
  | "carrier_concentration"
  | "power_factor"
  | "hall_mobility"
  | "weighted_mobility"
  | "pisarenko"
  | "jonker"
  | "band_diagram";

export const INITIAL_SWEEP_TEMPERATURE_K = 300;

export const INITIAL_CHART_PANELS: readonly ChartTab[] = [
  "seebeck",
  "resistivity",
  "hall",
  "band_diagram",
];

/** Kept with its text in memory only, as a new mapping sends it again. */
export interface SingleFile {
  name: string;
  text: string;
  mapping: readonly ColumnRead[];
  table: ParsedTable | null;
  loading: boolean;
  failure: string | null;
  request: number;
}

export interface Selection {
  parameterization?: "explicit_density_v1" | "explicit_fermi_v1";
  bands?: CompositionBand[];
  carrierType?: "p" | "n" | undefined;
  bandConfiguration?: "vb_vb" | "vb_cb" | "cb_cb";
  netElectronDensityPerM3?: number | undefined;
  /** False holds m₁ in an explicit DPB S + ρ + R_H fit; unset or true fits it (`heldForFit`). */
  fitAbsoluteMass?: boolean | undefined;
  legacySource?: string | undefined;
  model: string | null;
  fitMode: string | null;
  scattering: string | null;
  band1Degeneracy: number;
  band2Degeneracy: number;
  minTemperatureK: number | null;
  maxTemperatureK: number | null;
}

export type IterationParameters = Record<string, number | null>;

/**
 * χ² compares only within a stage: "quick" uses a subset of the points, "final" the best curves'
 * errors.
 */
export interface IterationPoint {
  iteration: number;
  chi2: number;
  stage: "quick" | "all" | "final" | "result";
  /** A change of start is a jump between minima, not a step. */
  start: string | null;
  elapsedS: number;
  parameters: IterationParameters;
}

export type FitState =
  | { status: "idle" }
  | { status: "waiting" }
  | {
      status: "running";
      iteration: number | null;
      lastParameters: IterationParameters | null;
      trace?: readonly IterationPoint[];
      lastStart?: string | null;
    }
  | {
      status: "stopped";
      iteration: number | null;
      lastParameters: IterationParameters | null;
      trace?: readonly IterationPoint[];
      kept?: number;
    }
  | { status: "done"; result: FitResult; trace?: readonly IterationPoint[] }
  | { status: "failed"; failure: FitFailure };

const INITIAL_SELECTION: Selection = {
  model: null,
  fitMode: null,
  scattering: null,
  band1Degeneracy: 1,
  band2Degeneracy: 1,
  minTemperatureK: null,
  maxTemperatureK: null,
};

const INITIAL_INTERPOLATION: InterpolationState = {
  enabled: false,
  loading: false,
  values: {},
  failed: [],
  failure: null,
};

interface DataSourceFiles {
  data: Partial<Record<Quantity, SessionData>>;
  singleFile: SingleFile | null;
}

function filesToKeep({
  data,
  singleFile,
}: DataSourceFiles): DataSourceFiles | null {
  if (singleFile?.loading === true && singleFile.table === null) {
    return null;
  }
  return {
    data,
    singleFile:
      singleFile === null
        ? null
        : {
            ...singleFile,
            mapping: singleFile.table?.mapping ?? singleFile.mapping,
            loading: false,
            // No later answer belongs to it, as ids of requests start at 1.
            request: 0,
          },
  };
}

/** R_H > 0 on n-type S, or R_H < 0 on p-type, with bands of one type. */
export type HallSignConflict = "hall_positive_on_n" | "hall_negative_on_p";
export interface SignConflictSeen {
  code: HallSignConflict;
  seebeck: Measurement;
  hallTemperatures: readonly number[];
}

function conflictSeen(
  state: SessionState,
  outcome: GuessOutcome,
  seebeck: Measurement,
): SignConflictSeen | null {
  const code = outcome.warnings.find(
    (warning): warning is HallSignConflict =>
      warning === "hall_positive_on_n" || warning === "hall_negative_on_p",
  );
  const hall = state.data.hall?.measurement;
  return code === undefined || hall === undefined
    ? null
    : { code, seebeck, hallTemperatures: hall.temperature_k };
}
type GuessWarnings = (
  Schemas["GuessFound"]["warnings"][number] | HallSignConflict
)[];
export type NetRange = Schemas["NetRange"];

export type GuessOutcome =
  | {
      kind: "unsupported";
      reason:
        | "sign_change"
        | "too_few_temperatures"
        | "zero_seebeck"
        | "scattering_not_supported";
      warnings: GuessWarnings;
    }
  | {
      kind: "applied";
      netRange?: NetRange;
      warnings: GuessWarnings;
      fitModes?: readonly string[];
    }
  | { kind: "unchanged"; warnings: GuessWarnings }
  | {
      kind: "no_net";
      firstK: number;
      lastK: number;
      available: NetRange[];
      warnings: GuessWarnings;
    }
  | { kind: "not_finite"; warnings: GuessWarnings }
  | { kind: "needs_mass"; warnings: GuessWarnings }
  | { kind: "failed"; code: string; warnings: GuessWarnings };

interface GuessRecord {
  outcome: GuessOutcome;
  unchanged: Extract<GuessOutcome, { kind: "unchanged" }>;
  model: string;
  measurement: Measurement;
  parameters: SessionState["parameters"];
}

export interface CarryNotice {
  fromModel: string;
  names: readonly string[];
}

export interface SessionState {
  data: Partial<Record<Quantity, SessionData>>;
  selection: Selection;
  /** Per fit mode, in core units as the API takes them. */
  parameters: Record<string, Record<string, number>>;
  /** Values an automatic guess may replace, unlike values the user typed. */
  guessedParameters: Record<string, Record<string, number>>;
  fit: FitState;
  dataMode: DataMode;
  singleFile: SingleFile | null;
  otherSource: DataSourceFiles | null;
  interpolation: InterpolationState;
  chartPanels: readonly ChartTab[];
  sweepTemperatureK: number;
  guessPending: boolean;
  hallSignConflict: SignConflictSeen | null;
  guess: GuessRecord | null;
  fitStartNet: NetRange | null;
  fitStartNumerical: boolean;
  /** In core units. */
  fitStartValues: Record<string, number> | null;
  parameterResets: number;
  /** Not bumped by a change of mode, so a pending guess can tell if its values still stand. */
  parameterEdits: number;
  carryNotice: CarryNotice | null;
  /** In core units. */
  customBounds: Record<string, Record<string, FitBounds>>;
  held: Record<string, readonly string[]>;
  /** Only the user sets it; a fit runs only while it equals the current `assumptionsKey`. */
  acceptedAssumptions: Record<string, string>;
  slotsReading: readonly Quantity[];
  savedModelSettings: Record<string, ModelSettings>;
  restored: Restored | null;
  /** In memory only, at most `MAX_RUNS`, each kept as it was when it ended. */
  runs: readonly FitRun[];

  setChartPanel: (index: number, tab: ChartTab) => void;
  setSweepTemperature: (temperatureK: number) => void;
  chooseModel: (
    model: string,
    settings: ModelSettings,
    modes?: { from: FitModeDescription; to: FitModeDescription },
  ) => void;
  flipSign: (quantity: Quantity) => void;
  setInterpolationEnabled: (enabled: boolean) => void;
  startInterpolation: () => void;
  stopInterpolation: () => void;
  finishInterpolation: (
    values: InterpolatedQuantities,
    failed: readonly Quantity[],
    failure?: string | null,
    failureReasons?: Partial<Record<Quantity, InterpolationFailureReason>>,
  ) => void;
  setDataMode: (mode: DataMode) => void;
  /** Returns the id of this request, so that a late answer to an older one can be ignored. */
  startSingleFile: (
    file: Pick<SingleFile, "name" | "text" | "mapping" | "table">,
  ) => number;
  finishSingleFile: (table: ParsedTable) => void;
  failSingleFile: (failure: string) => void;
  clearSingleFile: () => void;
  setData: (quantity: Quantity, data: SessionData) => void;
  removeData: (quantity: Quantity) => void;
  clearResults: () => void;
  confirmUnit: (quantity: Quantity) => void;
  setSelection: (selection: Partial<Selection>) => void;
  chooseFitMode: (
    selection: Partial<Selection>,
    from: FitModeDescription,
    to: FitModeDescription,
  ) => void;
  setParameters: (
    fitMode: string,
    values: Record<string, number>,
    replaceable?: readonly string[],
  ) => void;
  setParameter: (fitMode: string, name: string, value: number) => void;
  resetParameters: (fitMode: string) => void;
  setCustomBounds: (
    fitMode: string,
    parameter: string,
    bounds: FitBounds | null,
  ) => void;
  clearCustomBounds: (fitMode: string) => void;
  setHeld: (
    fitMode: string,
    parameter: string,
    held: boolean,
    defaults?: readonly string[],
  ) => void;
  acceptAssumptions: (fitMode: string, key: string) => void;
  fileReadStarted: (quantity: Quantity) => void;
  fileReadEnded: (quantity: Quantity) => void;
  guessStarted: () => void;
  guessFinished: (
    outcome: GuessOutcome,
    model: string,
    measurement: Measurement,
  ) => void;
  guessDropped: () => void;
  guessApplied: (
    modes: readonly { fitMode: string; values: Record<string, number> }[],
    outcome: GuessOutcome,
    model: string,
    measurement: Measurement,
  ) => void;
  fitRequested: (fitMode?: string, start?: Record<string, number>) => number;
  fitEvent: (run: number, event: FitEvent) => void;
  fitStopped: (run: number) => void;
  fitFailed: (run: number, failure: FitFailure) => void;
  restoreSession: (session: RestoredSession, from: RestoredFrom) => void;
  restoredFitStale: () => void;
}

export interface RestoredSession {
  dataMode: DataMode;
  data: Partial<Record<Quantity, SessionData>>;
  singleFile: Pick<SingleFile, "name" | "text" | "mapping" | "table"> | null;
  otherSource: {
    data: Partial<Record<Quantity, SessionData>>;
    singleFile: Pick<SingleFile, "name" | "text" | "mapping" | "table"> | null;
  } | null;
  chartPanels: readonly ChartTab[];
  savedModelSettings: Record<string, ModelSettings>;
  selection: Selection;
  parameters: SessionState["parameters"];
  guessedParameters?: SessionState["guessedParameters"];
  customBounds: SessionState["customBounds"];
  held: SessionState["held"];
  interpolationEnabled: boolean;
  fitStart: {
    values: Record<string, number> | null;
    net: NetRange | null;
    numerical: boolean;
  };
  result: FitResult | null;
  request: Schemas["FitApiRequest"] | null;
  runs?: readonly FitRun[];
}

export interface RestoredFrom {
  saved: string;
  appVersion: string;
  fitCoreVersion: string | null;
  serverCoreVersion: string | null;
}

export const MAX_RUNS = 10;

/** The session's own objects, never changed in place: a run is a snapshot without a copy. */
export interface FitRun {
  number: number;
  finishedAt: string;
  selection: Selection;
  parameters: Record<string, number>;
  start: Record<string, number> | null;
  customBounds: Record<string, FitBounds>;
  held: readonly string[];
  data: Partial<Record<Quantity, SessionData>>;
  interpolation: InterpolationState;
  result: FitResult;
}

export interface Restored extends RestoredFrom {
  /** The restored fit, the same object as `fit.result` while it stands. */
  result: FitResult | null;
  request: Schemas["FitApiRequest"] | null;
  stale: boolean;
}

function withoutMode<T>(
  values: Record<string, T>,
  fitMode: string,
): Record<string, T> {
  return Object.fromEntries(
    Object.entries(values).filter(([name]) => name !== fitMode),
  );
}

function withoutValues(interpolation: InterpolationState): InterpolationState {
  return { ...interpolation, values: {}, failed: [], failure: null };
}

export function isFitActive(fit: FitState): boolean {
  return fit.status === "waiting" || fit.status === "running";
}

const withoutOldResult = (fit: FitState): FitState =>
  isFitActive(fit) ? fit : { status: "idle" };

function selectionChange(
  state: SessionState,
  selection: Partial<Selection>,
): Partial<SessionState> {
  return {
    selection: { ...state.selection, ...selection },
    ...(selection.scattering !== undefined &&
    selection.scattering !== state.selection.scattering
      ? { guess: null }
      : {}),
    fit: withoutOldResult(state.fit),
  };
}

function noticeOf(
  fromModel: string,
  names: readonly string[],
): CarryNotice | null {
  return names.length === 0 ? null : { fromModel, names };
}

function withFitValues(
  parameters: SessionState["parameters"],
  fitMode: string | null,
  event: FitEvent,
): SessionState["parameters"] {
  const values =
    event.type === "iteration"
      ? event.parameters
      : event.type === "done"
        ? event.result.parameters
        : null;
  if (fitMode === null || values === null) {
    return parameters;
  }
  const finite: Record<string, number> = {};
  for (const [name, value] of Object.entries(values)) {
    if (value !== null) {
      finite[name] = value;
    }
  }
  return { ...parameters, [fitMode]: { ...parameters[fitMode], ...finite } };
}

/** A fit's values may be replaced by the next estimate; typed values it left stay the user's. */
function withFitGuesses(
  state: SessionState,
  parameters: SessionState["parameters"],
  fitMode: string | null,
): SessionState["guessedParameters"] {
  if (fitMode === null || parameters === state.parameters) {
    return state.guessedParameters;
  }
  const before = state.parameters[fitMode] ?? {};
  const guessed = { ...state.guessedParameters[fitMode] };
  for (const [name, value] of Object.entries(parameters[fitMode] ?? {})) {
    if (before[name] !== value || guessed[name] !== undefined) {
      guessed[name] = value;
    }
  }
  return { ...state.guessedParameters, [fitMode]: guessed };
}

function afterEvent(fit: FitState, event: FitEvent): FitState {
  switch (event.type) {
    case "started":
      return {
        status: "running",
        iteration: null,
        lastParameters: null,
      };
    case "iteration": {
      const before = fit.status === "running" ? (fit.trace ?? []) : [];
      const { chi2, stage, elapsed_s: elapsedS } = event;
      const trace =
        chi2 === null ||
        chi2 === undefined ||
        stage === null ||
        stage === undefined ||
        elapsedS === null ||
        elapsedS === undefined
          ? undefined
          : [
              ...before,
              {
                iteration: event.iteration,
                chi2,
                stage,
                start: event.start ?? null,
                elapsedS,
                parameters: event.parameters,
              },
            ];
      return {
        status: "running",
        iteration: event.iteration,
        lastParameters: event.parameters,
        ...(event.start == null ? {} : { lastStart: event.start }),
        ...(trace === undefined ? {} : { trace }),
      };
    }
    case "done":
      return fit.status === "running" && fit.trace !== undefined
        ? { status: "done", result: event.result, trace: fit.trace }
        : { status: "done", result: event.result };
    case "error":
      return { status: "failed", failure: event.error };
    default:
      return fit;
  }
}

export function currentGuess(
  state: Pick<SessionState, "guess" | "data" | "parameters" | "selection">,
): GuessOutcome | null {
  const { guess } = state;
  if (guess === null || state.data.seebeck?.measurement !== guess.measurement) {
    return null;
  }
  if (guess.outcome.kind === "applied") {
    if (guess.parameters !== state.parameters) return null;
    if (
      guess.outcome.fitModes !== undefined &&
      !guess.outcome.fitModes.includes(state.selection.fitMode ?? "")
    ) {
      return guess.unchanged;
    }
  }
  return guess.outcome;
}

export function readsFiles(
  state: Pick<SessionState, "slotsReading" | "singleFile">,
): boolean {
  return state.slotsReading.length > 0 || state.singleFile?.loading === true;
}

export function holdsFiles(
  state: Pick<SessionState, "data" | "singleFile" | "otherSource">,
): boolean {
  const { data, singleFile, otherSource } = state;
  return (
    Object.keys(data).length > 0 ||
    singleFile?.table != null ||
    (otherSource !== null &&
      (Object.keys(otherSource.data).length > 0 ||
        otherSource.singleFile?.table != null))
  );
}

/** In memory only, never persisted, as measurements must not be stored. No display text. */
export const createSessionStore = () =>
  create<SessionState>()((set) => {
    // Late events of an old run must not reach a newer one, or the wrong result would show.
    let currentRun = 0;
    let currentFitMode: string | null = null;
    // What the current fit was asked with, as the session can change while it runs.
    let currentInputs: Pick<
      FitRun,
      "selection" | "start" | "customBounds" | "held" | "data" | "interpolation"
    > | null = null;
    let lastRequest = 0;

    return {
      data: {},
      selection: INITIAL_SELECTION,
      parameters: {},
      guessedParameters: {},
      fit: { status: "idle" },
      dataMode: "separate",
      singleFile: null,
      otherSource: null,
      interpolation: INITIAL_INTERPOLATION,
      chartPanels: INITIAL_CHART_PANELS,
      sweepTemperatureK: INITIAL_SWEEP_TEMPERATURE_K,
      guessPending: false,
      guess: null,
      hallSignConflict: null,
      fitStartNet: null,
      fitStartNumerical: false,
      fitStartValues: null,
      parameterResets: 0,
      parameterEdits: 0,
      carryNotice: null,
      customBounds: {},
      held: {},
      acceptedAssumptions: {},
      slotsReading: [],
      savedModelSettings: {},
      restored: null,
      runs: [],

      restoreSession: (session, from) => {
        currentRun += 1;
        currentFitMode = null;
        set((state) => ({
          data: session.data,
          dataMode: session.dataMode,
          singleFile:
            session.singleFile === null
              ? null
              : {
                  ...session.singleFile,
                  loading: false,
                  failure: null,
                  request: 0,
                },
          otherSource:
            session.otherSource === null
              ? null
              : {
                  data: session.otherSource.data,
                  singleFile:
                    session.otherSource.singleFile === null
                      ? null
                      : {
                          ...session.otherSource.singleFile,
                          loading: false,
                          failure: null,
                          request: 0,
                        },
                },
          chartPanels: session.chartPanels,
          selection: session.selection,
          parameters: session.parameters,
          guessedParameters: session.guessedParameters ?? {},
          customBounds: session.customBounds,
          held: session.held,
          // The user accepts the assumptions of a session file as of any other, before a fit.
          acceptedAssumptions: {},
          interpolation: {
            ...INITIAL_INTERPOLATION,
            enabled: session.interpolationEnabled,
          },
          fit:
            session.result === null
              ? { status: "idle" }
              : { status: "done", result: session.result },
          fitStartValues: session.fitStart.values,
          fitStartNet: session.fitStart.net,
          fitStartNumerical: session.fitStart.numerical,
          guess: null,
          guessPending: false,
          hallSignConflict: null,
          slotsReading: [],
          savedModelSettings: session.savedModelSettings,
          parameterResets: state.parameterResets + 1,
          parameterEdits: state.parameterEdits + 1,
          carryNotice: null,
          restored: {
            ...from,
            result: session.result,
            request: session.request,
            stale: false,
          },
          runs: session.runs ?? [],
        }));
      },
      restoredFitStale: () => {
        set((state) =>
          state.restored === null ||
          state.fit.status !== "done" ||
          state.fit.result !== state.restored.result
            ? {}
            : {
                fit: { status: "idle" },
                restored: { ...state.restored, stale: true },
              },
        );
      },

      fileReadStarted: (quantity) => {
        set((state) => ({
          slotsReading: [
            ...state.slotsReading.filter((slot) => slot !== quantity),
            quantity,
          ],
        }));
      },
      fileReadEnded: (quantity) => {
        set((state) => ({
          slotsReading: state.slotsReading.filter((slot) => slot !== quantity),
        }));
      },
      guessStarted: () => {
        set({ guessPending: true, guess: null });
      },
      guessFinished: (outcome, model, measurement) => {
        set((state) => ({
          guessPending: false,
          hallSignConflict: conflictSeen(state, outcome, measurement),
          guess: {
            unchanged: { kind: "unchanged", warnings: outcome.warnings },
            outcome,
            model,
            measurement,
            parameters: state.parameters,
          },
        }));
      },
      guessDropped: () => {
        set({ guessPending: false, guess: null });
      },
      guessApplied: (modes, outcome, model, measurement) => {
        set((state) => {
          const parameters = { ...state.parameters };
          const guessedParameters = { ...state.guessedParameters };
          for (const { fitMode, values } of modes) {
            parameters[fitMode] = { ...parameters[fitMode], ...values };
            guessedParameters[fitMode] = {
              ...guessedParameters[fitMode],
              ...values,
            };
          }
          return {
            parameters,
            parameterEdits: state.parameterEdits + 1,
            guessedParameters,
            guessPending: false,
            hallSignConflict: conflictSeen(state, outcome, measurement),
            guess: {
              outcome,
              model,
              measurement,
              parameters,
              unchanged: { kind: "unchanged", warnings: outcome.warnings },
            },
            fit: withoutOldResult(state.fit),
          };
        });
      },
      setSweepTemperature: (temperatureK) => {
        set({ sweepTemperatureK: temperatureK });
      },
      setChartPanel: (index, tab) => {
        set((state) => ({
          chartPanels: state.chartPanels.map((old, at) =>
            at === index ? tab : old,
          ),
        }));
      },
      chooseModel: (model, settings, modes) => {
        set((state) => {
          const { selection } = state;
          if (selection.model === model) {
            return state;
          }
          return {
            ...(modes === undefined
              ? {}
              : carryParameters(state, modes.from, modes.to)),
            carryNotice:
              modes === undefined || selection.model === null
                ? null
                : noticeOf(
                    selection.model,
                    carriedNames(state, modes.from, modes.to),
                  ),
            savedModelSettings:
              selection.model === null
                ? state.savedModelSettings
                : {
                    ...state.savedModelSettings,
                    [selection.model]: {
                      fitMode: selection.fitMode,
                      scattering: selection.scattering,
                      band1Degeneracy: selection.band1Degeneracy,
                      band2Degeneracy: selection.band2Degeneracy,
                    },
                  },
            selection: { ...selection, ...settings, model },
            fit: withoutOldResult(state.fit),
          };
        });
      },
      setInterpolationEnabled: (enabled) => {
        set((state) => ({
          interpolation: { ...INITIAL_INTERPOLATION, enabled },
          fit: withoutOldResult(state.fit),
        }));
      },
      startInterpolation: () => {
        set((state) => ({
          interpolation: {
            ...state.interpolation,
            loading: true,
            failure: null,
          },
        }));
      },
      stopInterpolation: () => {
        set((state) =>
          state.interpolation.loading
            ? { interpolation: { ...state.interpolation, loading: false } }
            : state,
        );
      },
      finishInterpolation: (
        values,
        failed,
        failure = null,
        failureReasons = {},
      ) => {
        set((state) => ({
          interpolation: {
            ...state.interpolation,
            loading: false,
            // The server reads the file as written; a sign the user flipped is flipped here.
            values: Object.fromEntries(
              Object.entries(values).map(([quantity, result]) => [
                quantity,
                state.data[quantity as Quantity]?.signFlipped === true &&
                result !== undefined
                  ? {
                      ...result,
                      values: result.values.map((value) =>
                        value === null ? null : -value,
                      ),
                    }
                  : result,
              ]),
            ),
            failed,
            failureReasons,
            failure,
          },
        }));
      },
      setDataMode: (mode) => {
        set((state) =>
          state.dataMode === mode
            ? state
            : {
                dataMode: mode,
                data: state.otherSource?.data ?? {},
                singleFile: state.otherSource?.singleFile ?? null,
                otherSource: filesToKeep(state),
                interpolation: withoutValues(state.interpolation),
                fit: withoutOldResult(state.fit),
              },
        );
      },
      startSingleFile: (file) => {
        lastRequest += 1;
        set({
          singleFile: {
            ...file,
            loading: true,
            failure: null,
            request: lastRequest,
          },
        });
        return lastRequest;
      },
      finishSingleFile: (table) => {
        set((state) =>
          state.singleFile === null
            ? state
            : {
                singleFile: {
                  ...state.singleFile,
                  table,
                  mapping: table.mapping,
                  loading: false,
                },
              },
        );
      },
      failSingleFile: (failure) => {
        set((state) =>
          state.singleFile === null
            ? state
            : { singleFile: { ...state.singleFile, loading: false, failure } },
        );
      },
      clearSingleFile: () => {
        set({ singleFile: null });
      },
      setData: (quantity, data) => {
        set((state) => ({
          data: { ...state.data, [quantity]: data },
          interpolation: withoutValues(state.interpolation),
          fit: withoutOldResult(state.fit),
        }));
      },
      flipSign: (quantity) => {
        set((state) => {
          const entry = state.data[quantity];
          if (entry === undefined) return state;
          const flipped: SessionData = {
            ...entry,
            measurement: {
              ...entry.measurement,
              values: entry.measurement.values.map((value) => -value),
            },
            signFlipped: entry.signFlipped !== true,
          };
          return {
            data: { ...state.data, [quantity]: flipped },
            interpolation: withoutValues(state.interpolation),
            fit: withoutOldResult(state.fit),
          };
        });
      },
      confirmUnit: (quantity) => {
        set((state) => {
          const entry = state.data[quantity];
          return entry === undefined
            ? state
            : {
                data: {
                  ...state.data,
                  [quantity]: { ...entry, unitConfirmed: true },
                },
              };
        });
      },
      clearResults: () => {
        set((state) => ({
          fit: isFitActive(state.fit) ? state.fit : { status: "idle" },
          runs: [],
          restored: null,
        }));
      },
      removeData: (quantity) => {
        set((state) => {
          const data = Object.fromEntries(
            Object.entries(state.data).filter(([name]) => name !== quantity),
          );
          return {
            data,
            interpolation: withoutValues(state.interpolation),
            fit: withoutOldResult(state.fit),
          };
        });
      },
      setSelection: (selection) => {
        set((state) => selectionChange(state, selection));
      },
      chooseFitMode: (selection, from, to) => {
        set((state) => ({
          ...carryParameters(state, from, to),
          ...selectionChange(state, selection),
          carryNotice: null,
        }));
      },
      setParameters: (fitMode, values, replaceable = []) => {
        set((state) => ({
          parameters: { ...state.parameters, [fitMode]: values },
          parameterEdits: state.parameterEdits + 1,
          guessedParameters:
            replaceable.length === 0
              ? withoutMode(state.guessedParameters, fitMode)
              : {
                  ...state.guessedParameters,
                  [fitMode]: Object.fromEntries(
                    replaceable.flatMap((name) =>
                      values[name] === undefined ? [] : [[name, values[name]]],
                    ),
                  ),
                },
          fit: withoutOldResult(state.fit),
        }));
      },
      setParameter: (fitMode, name, value) => {
        set((state) => ({
          guessedParameters: {
            ...state.guessedParameters,
            [fitMode]: Object.fromEntries(
              Object.entries(state.guessedParameters[fitMode] ?? {}).filter(
                ([parameter]) => parameter !== name,
              ),
            ),
          },
          parameters: {
            ...state.parameters,
            [fitMode]: { ...state.parameters[fitMode], [name]: value },
          },
          parameterEdits: state.parameterEdits + 1,
          fit: withoutOldResult(state.fit),
        }));
      },
      setCustomBounds: (fitMode, parameter, bounds) => {
        set((state) => {
          const kept = Object.entries(state.customBounds[fitMode] ?? {}).filter(
            ([name]) => name !== parameter,
          );
          return {
            customBounds: {
              ...state.customBounds,
              [fitMode]: Object.fromEntries(
                bounds === null ? kept : [...kept, [parameter, bounds]],
              ),
            },
            fit: withoutOldResult(state.fit),
          };
        });
      },
      setHeld: (fitMode, parameter, held, defaults = []) => {
        set((state) => {
          const kept = (state.held[fitMode] ?? defaults).filter(
            (name) => name !== parameter,
          );
          return {
            held: {
              ...state.held,
              [fitMode]: held ? [...kept, parameter] : kept,
            },
            fit: withoutOldResult(state.fit),
          };
        });
      },
      acceptAssumptions: (fitMode, key) => {
        set((state) => ({
          acceptedAssumptions: { ...state.acceptedAssumptions, [fitMode]: key },
        }));
      },
      clearCustomBounds: (fitMode) => {
        set((state) => ({
          customBounds: withoutMode(state.customBounds, fitMode),
          fit: withoutOldResult(state.fit),
        }));
      },
      resetParameters: (fitMode) => {
        set((state) => ({
          guessedParameters: withoutMode(state.guessedParameters, fitMode),
          customBounds: withoutMode(state.customBounds, fitMode),
          held: Object.fromEntries(
            Object.entries(state.held).filter(([name]) => name !== fitMode),
          ),
          parameters: Object.fromEntries(
            Object.entries(state.parameters).filter(
              ([name]) => name !== fitMode,
            ),
          ),
          parameterResets: state.parameterResets + 1,
          parameterEdits: state.parameterEdits + 1,
          carryNotice: null,
          fit: withoutOldResult(state.fit),
        }));
      },
      fitRequested: (fitMode, start) => {
        currentRun += 1;
        currentFitMode = fitMode ?? null;
        set((state) => {
          const guess = currentGuess(state);
          currentInputs =
            fitMode === undefined
              ? null
              : {
                  selection: state.selection,
                  start: start ?? null,
                  customBounds: state.customBounds[fitMode] ?? {},
                  held: state.held[fitMode] ?? [],
                  data: state.data,
                  interpolation: state.interpolation,
                };
          return {
            restored: null,
            fit: { status: "waiting" },
            fitStartValues: start ?? null,
            fitStartNumerical:
              guess?.kind === "applied" &&
              !guess.netRange &&
              state.guess?.model === state.selection.model,
            fitStartNet:
              guess?.kind === "applied" &&
              state.guess?.model === state.selection.model
                ? (guess.netRange ?? null)
                : null,
          };
        });
        return currentRun;
      },
      // An event after a stop belongs to a fit that no longer counts.
      fitEvent: (run, event) => {
        set((state) => {
          if (run !== currentRun || !isFitActive(state.fit)) {
            return state;
          }
          const parameters = withFitValues(
            state.parameters,
            currentFitMode,
            event,
          );
          const fit = afterEvent(state.fit, event);
          const mode = currentFitMode;
          const inputs = currentInputs;
          const kept =
            event.type === "done" &&
            event.result.status !== "failed" &&
            mode !== null &&
            inputs !== null
              ? [
                  ...state.runs,
                  {
                    ...inputs,
                    number: (state.runs.at(-1)?.number ?? 0) + 1,
                    finishedAt: new Date().toISOString(),
                    parameters: parameters[mode] ?? {},
                    result: event.result,
                  },
                ].slice(-MAX_RUNS)
              : state.runs;
          return {
            fit,
            parameters,
            guessedParameters: withFitGuesses(state, parameters, mode),
            parameterEdits:
              parameters === state.parameters
                ? state.parameterEdits
                : state.parameterEdits + 1,
            runs: kept,
          };
        });
      },
      fitStopped: (run) => {
        set((state) => {
          if (run !== currentRun) {
            return state;
          }
          if (state.fit.status === "waiting") {
            return {
              fit: {
                ...state.fit,
                status: "stopped",
                iteration: null,
                lastParameters: null,
              },
            };
          }
          if (state.fit.status === "running") {
            const trace = state.fit.trace ?? [];
            const kept = bestSoFar(trace);
            const point = kept === null ? undefined : trace[kept];
            if (kept === null || point === undefined) {
              return { fit: { ...state.fit, status: "stopped" } };
            }
            // The engine sends starts worse than an earlier one too: a stop keeps the best so far.
            const parameters = withFitValues(state.parameters, currentFitMode, {
              type: "iteration",
              iteration: point.iteration,
              parameters: point.parameters,
            });
            return {
              fit: {
                ...state.fit,
                status: "stopped",
                lastParameters: point.parameters,
                kept,
              },
              parameters,
              parameterEdits:
                parameters === state.parameters
                  ? state.parameterEdits
                  : state.parameterEdits + 1,
            };
          }
          return state;
        });
      },
      fitFailed: (run, failure) => {
        set((state) =>
          run === currentRun && isFitActive(state.fit)
            ? { fit: { status: "failed", failure } }
            : state,
        );
      },
    };
  });

/** With the switch on, no usable finite values gives null rather than the measured data. */
export function fitData(
  state: Pick<SessionState, "data" | "interpolation">,
  quantity: Quantity,
): FitData | null {
  const entry = state.data[quantity];
  if (entry === undefined) {
    return null;
  }
  if (!state.interpolation.enabled) {
    const { temperature_k, values } = entry.measurement;
    return { temperature_k, values, extrapolated: entry.extrapolated };
  }
  if (state.interpolation.loading) {
    return null;
  }
  const result = state.interpolation.values[quantity];
  if (result?.values.some((value) => value === null) !== false) {
    return null;
  }
  return {
    temperature_k: result.temperature_k,
    values: result.values as number[],
    extrapolated: result.extrapolated,
  };
}

export const useSessionStore = createSessionStore();
