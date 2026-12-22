import type { components } from "@seeband/api-client";

import type { LoadedQuantity, Quantity, Schema } from "@shared/api";

import type { UnitDoubtIssue } from "../lib/units";

type Schemas = components["schemas"];

export const loadedAs = (
  quantity: Quantity,
  data: Pick<SessionData, "measurement"> | undefined,
): LoadedQuantity => data?.measurement.loaded_as ?? quantity;

/** Demo data keep their label, as it must show wherever they appear. */
export type DataSource =
  { kind: "file"; name: string } | { kind: "demo"; messageKey: string };

export interface SessionData {
  measurement: Schema<"MeasurementResponse">;
  source: DataSource;
  extrapolated: boolean;
  /** In memory only; interpolating sends it again. */
  text: string;
  mapping?: readonly Schema<"ColumnRole">[] | undefined;
  readAs?: readonly Schema<"ColumnRead">[] | undefined;
  unitDoubts?: readonly UnitDoubtIssue[] | undefined;
  firstRow?: FirstRow | undefined;
  unitConfirmed?: boolean | undefined;
  /** R_H files may hold |R_H| or another sign convention; the file's text keeps the original. */
  signFlipped?: boolean | undefined;
}

export const hasOpenUnitDoubt = (
  entry: Pick<SessionData, "unitDoubts" | "unitConfirmed"> | undefined,
): boolean =>
  (entry?.unitDoubts?.length ?? 0) > 0 && entry?.unitConfirmed !== true;

export interface FirstRow {
  written: readonly string[];
  si: readonly (number | null)[];
}

export const writtenRow = (
  table: Schema<"ParseResponse">,
  row: number,
): readonly string[] | undefined => {
  const texts: Schema<"ParseResponse">["preview_text"] | undefined =
    table.preview_text;

  return texts?.[row] ?? table.preview[row]?.map(String);
};

export const firstRowOf = (
  table: Schema<"ParseResponse">,
): FirstRow | undefined => {
  const written = writtenRow(table, 0);
  const si = table.preview_si[0];

  return written === undefined || si === undefined
    ? undefined
    : { written, si };
};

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

export type DataMode = "separate" | "single";

/** Kept with its text in memory only, as a new mapping sends it again. */
export interface SingleFile {
  name: string;
  text: string;
  mapping: readonly Schema<"ColumnRead">[];
  table: Schema<"ParseResponse"> | null;
  loading: boolean;
  failure: string | null;
  request: number;
}
