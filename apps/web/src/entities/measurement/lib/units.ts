import type { components } from "@seeband/api-client";

import { SHARED_STRINGS } from "@shared/config";

import { MEASUREMENT_STRINGS } from "../config/strings";
import type { Role } from "./column-choice";

type ColumnRole = components["schemas"]["ColumnRole"];
type ColumnRead = components["schemas"]["ColumnRead"];
type Issue = components["schemas"]["IssueResponse"];

/** The core holds the conversions, and converts to SI. */
export type Unit = NonNullable<ColumnRole["unit"]>;

/** SI first, as the core's `input-data.md` lists them; a test checks them against the contract. */
export const UNITS_OF: Readonly<Record<Role, readonly [Unit, ...Unit[]]>> = {
  temperature: ["K", "C"],
  seebeck: ["V/K", "uV/K", "mV/K"],
  // By length unit, so that µΩ·m and µΩ·cm, 100× apart, do not sit side by side.
  resistivity: ["Ohm*m", "uOhm*m", "Ohm*cm", "mOhm*cm", "uOhm*cm"],
  conductivity: ["S/m", "S/cm"],
  hall: ["m^3/C", "cm^3/C"],
};

export const unitOf = (
  mapping: readonly ColumnRole[] | undefined,
  role: Role,
): Unit =>
  mapping?.find((item) => item.role === role)?.unit ?? UNITS_OF[role][0];

/** No header unit, an unreadable one or no header; a user's choice, even of SI, ends it. */
export const unitIsDefault = (
  item: Pick<ColumnRead, "unit_source"> | undefined,
) => item?.unit_source === "default";

/**
 * Units only where a user chose them, so header units are read again and SI defaults stay marked.
 */
export const requestMapping = (readAs: readonly ColumnRead[]): ColumnRole[] =>
  readAs.map(({ column, role, unit, unit_source: source }) =>
    unit != null && (source === "chosen" || source == null)
      ? { column, role, unit }
      : { column, role },
  );

export const withUnit = (
  mapping: readonly ColumnRole[],
  role: Role,
  unit: Unit,
): ColumnRole[] =>
  mapping.map((item) => (item.role === role ? { ...item, unit } : item));

/** A user must see either kind of doubt before a fit. */
export type UnitDoubt = Extract<
  Issue["code"],
  "implausible_magnitude" | "unit_assumed"
>;

export interface UnitDoubtIssue {
  code: UnitDoubt;
  direction?: Issue["direction"];
}

export const isUnitDoubt = (code: Issue["code"]): code is UnitDoubt =>
  code === "implausible_magnitude" || code === "unit_assumed";

export const columnOf = (
  mapping: readonly ColumnRole[] | undefined,
  role: Role,
): number | undefined => mapping?.find((item) => item.role === role)?.column;

export const unitDoubts = (
  warnings: readonly Issue[],
  column: number | undefined,
): UnitDoubtIssue[] => {
  if (column === undefined) {
    return [];
  }

  return warnings.flatMap(({ code, column: at, direction }) =>
    at === column && isUnitDoubt(code) ? [{ code, direction }] : [],
  );
};

/**
 * For a unit read in SI by default, names the lab units that would give that side; else the unit to
 * check. Without a side, only that the size looks wrong.
 */
export const unitDoubtMessage = (
  doubt: UnitDoubtIssue,
  role: Role,
  item: Pick<ColumnRead, "unit" | "unit_source"> | undefined,
): string => {
  const { data: text } = MEASUREMENT_STRINGS;
  const { direction } = doubt;

  if (
    doubt.code === "unit_assumed" ||
    role === "temperature" ||
    direction == null
  ) {
    return text.issues[doubt.code];
  }

  return implausibleMessage(direction, role, item);
};

const implausibleMessage = (
  direction: NonNullable<UnitDoubtIssue["direction"]>,
  role: Exclude<Role, "temperature">,
  item: Pick<ColumnRead, "unit" | "unit_source"> | undefined,
): string => {
  const { data: text } = MEASUREMENT_STRINGS;
  const size = text.implausible.size[direction];
  const unit = item?.unit ?? UNITS_OF[role][0];
  const label = SHARED_STRINGS.data.units[unit];

  if (item?.unit_source === "header") {
    return text.implausible.inHeaderUnit(size, label);
  }

  if (item?.unit_source === "chosen" || unit !== UNITS_OF[role][0]) {
    return text.implausible.inChosenUnit(size, label);
  }
  const hint =
    text.implausible.hints[role]?.[direction] ?? text.implausible.checkColumn;

  return `${text.implausible.inSi(size, text.implausible.names[role], label)} ${hint}`;
};
