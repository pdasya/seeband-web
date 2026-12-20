import type { components } from "@seeband/api-client";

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

export type ParsedTable = Schemas["ParseResponse"];
export type ColumnRole = Schemas["ColumnRole"];
export type ColumnRead = Schemas["ColumnRead"];
export type Measurement = Schemas["MeasurementResponse"];
export type FitResult = Schemas["FitResponse"];
export type NetRange = Schemas["NetRange"];
export type ModelDescription = Schemas["ModelResponse"];
export type FitModeDescription = Schemas["FitModeResponse"];
export type ParameterDescription = Schemas["ParameterResponse"];
export type FitBounds = Schemas["BoundsInput"];
