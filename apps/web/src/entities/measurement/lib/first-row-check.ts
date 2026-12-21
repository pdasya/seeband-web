import type { LoadedQuantity, Quantity } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";

import { MEASUREMENT_STRINGS } from "../config/strings";
import { loadedAs, type SessionData } from "../model/types";
import { columnOf, unitOf } from "./units";

/** The server converts each value to SI; here SI is only scaled for display, as the charts do. */

export type CheckedRole = "temperature" | LoadedQuantity;

const DISPLAY_UNITS: Readonly<
  Record<CheckedRole, { unit: string; factor: number }>
> = {
  temperature: { unit: "K", factor: 1 },
  seebeck: { unit: "µV/K", factor: 1e6 },
  resistivity: { unit: "µΩ·m", factor: 1e6 },
  conductivity: { unit: "S/m", factor: 1 },
  hall: { unit: "cm³/C", factor: 1e6 },
};

/**
 * In display units. Outside them a value is probably in another unit, but may be right, so it only
 * warns.
 */
export const PLAUSIBLE: Readonly<
  Record<CheckedRole, { min: number; max: number }>
> = {
  temperature: { min: 0, max: 1500 },
  seebeck: { min: 0.5, max: 3000 },
  resistivity: { min: 0.01, max: 1e6 },
  conductivity: { min: 1, max: 1e9 },
  hall: { min: 1e-4, max: 1e4 },
};

const MINUS = "−";

export const formatDisplay = (value: number): string =>
  roundedNumber(
    value,
    value !== 0 && (Math.abs(value) < 0.01 || Math.abs(value) >= 1e5),
  );

const roundedNumber = (value: number, exponential: boolean): string => {
  if (value === 0) {
    return "0";
  }
  const size = Math.abs(value);
  let text: string;

  if (exponential) {
    const [mantissa = "", exponent = "0"] = size.toExponential(2).split("e");
    const power = Number(exponent);
    text = `${String(Number(mantissa))}e${power < 0 ? MINUS : ""}${String(Math.abs(power))}`;
  } else {
    text = String(Number(size.toFixed(2)));
  }

  return `${value < 0 ? MINUS : ""}${text.replace(".", ",")}`;
};

export const isUnusual = (role: CheckedRole, display: number): boolean => {
  const { min, max } = PLAUSIBLE[role];
  const size = role === "temperature" ? display : Math.abs(display);

  return size < min || size > max;
};

export interface CheckedValue {
  role: CheckedRole;
  /** In display units. */
  value: number;
  unusual: boolean;
}

export const checkValue = (role: CheckedRole, si: number): CheckedValue => {
  const value = si * DISPLAY_UNITS[role].factor;

  return { role, value, unusual: isUnusual(role, value) };
};

export const writtenNumber = (written: string): string => {
  const text = written.trim();
  const value = Number(text.replace(",", "."));

  if (text === "" || !Number.isFinite(value)) {
    return text.replace(".", ",").replaceAll("-", MINUS);
  }
  const size = Math.abs(value);

  return roundedNumber(
    value,
    /e/i.test(text) || (size !== 0 && (size < 0.01 || size >= 1e5)),
  );
};

export const checkedText = (
  symbol: string,
  written: string,
  unit: string,
  checked: CheckedValue,
): string => {
  const familiar = `${formatDisplay(checked.value)} ${DISPLAY_UNITS[checked.role].unit}`;

  return unit === DISPLAY_UNITS[checked.role].unit
    ? `${symbol} ${writtenNumber(written)} ${unit}`
    : `${symbol} ${writtenNumber(written)} ${unit} = ${familiar}`;
};

export const slotCheck = (
  quantity: Quantity,
  entry: SessionData | undefined,
): { line: string; unusual: boolean } | null => {
  const { firstRow, readAs } = entry ?? {};

  if (entry === undefined || firstRow === undefined || readAs === undefined) {
    return null;
  }
  const loaded = loadedAs(quantity, entry);
  const values = (["temperature", loaded] as const).flatMap((role) => {
    const column = columnOf(readAs, role);
    const si = column === undefined ? null : firstRow.si[column];
    const written = column === undefined ? undefined : firstRow.written[column];

    if (si === null || si === undefined || written === undefined) {
      return [];
    }
    const checked = checkValue(role, si);
    const symbol =
      role === "temperature"
        ? "T"
        : SHARED_STRINGS.data.quantities[role].symbol;

    return [
      {
        checked,
        text: checkedText(
          symbol,
          written,
          SHARED_STRINGS.data.units[unitOf(readAs, role)],
          checked,
        ),
      },
    ];
  });

  if (values.length === 0) {
    return null;
  }
  const unusual = values.some(({ checked }) => checked.unusual);

  return {
    line:
      MEASUREMENT_STRINGS.data.firstRowCheck(
        values.map(({ text }) => text).join(" · "),
      ) + (unusual ? MEASUREMENT_STRINGS.data.unusualUnit : ""),
    unusual,
  };
};
