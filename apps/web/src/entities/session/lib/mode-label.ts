import type { Quantity, Schema } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";

/** A fit mode by the symbols of its quantities, such as "S + ρ". */
export const modeLabel = (mode: Schema<"FitModeResponse">): string =>
  mode.quantities
    .map(
      (quantity: Quantity) => SHARED_STRINGS.data.quantities[quantity].symbol,
    )
    .join(" + ");
