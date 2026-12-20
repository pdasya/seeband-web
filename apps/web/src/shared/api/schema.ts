import type { Schema } from "@seeband/api-client";

export type { Schema } from "@seeband/api-client";

/** A conductivity loads as the resistivity ρ = 1/σ, so it is not a fit quantity. */
export type Quantity = Schema<"FitStageResponse">["quantity"];
export type LoadedQuantity = NonNullable<Schema<"ParseRequest">["expected"]>;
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

export const quantityOf = (loaded: LoadedQuantity): Quantity =>
  loaded === "conductivity" ? "resistivity" : loaded;
