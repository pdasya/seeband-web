import type { Schema } from "@seeband/api-client";
import type { components } from "@seeband/api-client";

import type { ModelSettings, Selection } from "@entities/fit-model/@x/session";
import type {
  DataMode,
  InterpolationState,
  SessionData,
  SingleFile,
} from "@entities/measurement/@x/session";
import type { Quantity } from "@shared/api";

import type { DataSlice } from "./data-slice";
import type { FitSlice } from "./fit-slice";
import type { GuessSlice } from "./guess-slice";
import type { RestoreSlice } from "./restore-slice";
import type { SelectionSlice } from "./selection-slice";
import type { ViewSlice } from "./view-slice";

type Schemas = components["schemas"];

export type FitBounds = Schemas["BoundsInput"];
export type FitFailure = Schemas["ErrorResponse"];
/** The fit modes of the chosen model, which a change of a parameter reaches where they take it. */
export type Modes = readonly Schema<"FitModeResponse">[];

export interface FitData {
  temperature_k: readonly number[];
  values: readonly number[];
  extrapolated: boolean;
}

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

type IterationParameters = Record<string, number | null>;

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
      lastStart?: string | null;
      kept?: number;
    }
  | {
      status: "done";
      result: Schema<"FitResponse">;
      trace?: readonly IterationPoint[];
    }
  | { status: "failed"; failure: FitFailure };

export const INITIAL_SELECTION: Selection = {
  model: null,
  fitMode: null,
  scattering: null,
  band1Degeneracy: 1,
  band2Degeneracy: 1,
  minTemperatureK: null,
  maxTemperatureK: null,
};

export const INITIAL_INTERPOLATION: InterpolationState = {
  enabled: false,
  loading: false,
  values: {},
  failed: [],
  failure: null,
};

export interface DataSourceFiles {
  data: Partial<Record<Quantity, SessionData>>;
  singleFile: SingleFile | null;
}

/** R_H > 0 on n-type S, or R_H < 0 on p-type, with bands of one type. */
export type HallSignConflict = "hall_positive_on_n" | "hall_negative_on_p";
export interface SignConflictSeen {
  code: HallSignConflict;
  seebeck: Schema<"MeasurementResponse">;
  hallTemperatures: readonly number[];
}

type GuessWarnings = (
  Schemas["GuessFound"]["warnings"][number] | HallSignConflict
)[];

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
      netRange?: Schema<"NetRange">;
      neural?: boolean;
      // DPB shows only its button's label, whichever candidate won.
      plain?: boolean;
      warnings: GuessWarnings;
      fitModes?: readonly string[];
    }
  | { kind: "unchanged"; warnings: GuessWarnings }
  | {
      kind: "no_net";
      firstK: number;
      lastK: number;
      available: Schema<"NetRange">[];
      warnings: GuessWarnings;
    }
  | { kind: "not_finite"; warnings: GuessWarnings }
  | { kind: "needs_mass"; warnings: GuessWarnings }
  | { kind: "failed"; code: string; warnings: GuessWarnings };

export interface GuessRecord {
  outcome: GuessOutcome;
  unchanged: Extract<GuessOutcome, { kind: "unchanged" }>;
  model: string;
  measurement: Schema<"MeasurementResponse">;
  parameters: SessionState["parameters"];
}

export interface CarryNotice {
  fromModel: string;
  names: readonly string[];
}

/** One store; each slice owns its fields and actions, and an action may set fields of others. */
export interface SessionState
  extends
    DataSlice,
    SelectionSlice,
    GuessSlice,
    FitSlice,
    ViewSlice,
    RestoreSlice {}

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
    net: Schema<"NetRange"> | null;
    numerical: boolean;
  };
  result: Schema<"FitResponse"> | null;
  request: Schemas["FitApiRequest"] | null;
  runs?: readonly FitRun[];
}

/** Models whose E_F could not become μ at 300 K in every respect, by their id. */
export interface FermiEnergyNotes {
  /** The hold of E_F now holds μ, which is another constraint. */
  held: string[];
  /** Bounds of E_F have no counterpart in μ, so the default ones stand. */
  bounds: string[];
  /** E_F left the bands empty at 0 K, so μ is the model's own start. */
  empty: string[];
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
  result: Schema<"FitResponse">;
}

export interface Restored extends RestoredFrom {
  /** The restored fit, the same object as `fit.result` while it stands. */
  result: Schema<"FitResponse"> | null;
  request: Schemas["FitApiRequest"] | null;
  stale: boolean;
}
