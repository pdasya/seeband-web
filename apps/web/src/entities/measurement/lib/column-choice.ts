import { type Quantity, quantityOf, type Schema } from "@shared/api";

import type { Unit } from "./units";

export type Role = Schema<"ColumnRole">["role"];

/** T first, as the desktop reads it; values alone cannot tell ρ from S, so the user names it. */
export const initialRoles = (columns: number): (Role | null)[] =>
  Array.from({ length: columns }, (_, column) =>
    column === 0 ? "temperature" : null,
  );

/** σ gives ρ = 1/σ. */
export const chosenQuantity = (
  roles: readonly (Role | null)[],
): Quantity | null => {
  const chosen = roles.filter((role) => role !== null);
  const quantities = chosen.filter((role) => role !== "temperature");
  const [only] = quantities;

  return chosen.length === 2 && quantities.length === 1 && only !== undefined
    ? quantityOf(only)
    : null;
};

/** With no unit, the server reads the column in SI. */
export const mappingOf = (
  roles: readonly (Role | null)[],
  units: readonly (Unit | null)[] = [],
): Schema<"ColumnRole">[] =>
  roles.flatMap((role, column) => {
    if (role === null) {
      return [];
    }
    const unit = units[column] ?? null;

    return unit === null ? [{ column, role }] : [{ column, role, unit }];
  });
