import { columnOf, unitOf } from "@/data/units";
import {
  loadedAs,
  type LoadedQuantity,
  type Quantity,
  type SessionData,
} from "@/session/store";
import { STRINGS } from "@/strings";

/**
 * A file's first row in familiar units, as a check of the units chosen for it. The server converts
 * each value to SI; here SI is only scaled for display, as the charts scale it.
 */

export type CheckedRole = "temperature" | LoadedQuantity;

/** The unit each role shows in, and the factor from its SI value to it. */
export const DISPLAY_UNITS: Readonly<
  Record<CheckedRole, { unit: string; factor: number }>
> = {
  temperature: { unit: "K", factor: 1 },
  seebeck: { unit: "µV/K", factor: 1e6 },
  resistivity: { unit: "µΩ·m", factor: 1e6 },
  conductivity: { unit: "S/m", factor: 1 },
  hall: { unit: "cm³/C", factor: 1e6 },
};

/**
 * The magnitudes, in display units, that real samples give. A value outside is probably in another
 * unit than chosen; it can still be right, so it is a warning that never stops a fit. Kept in one
 * place to tune.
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

/**
 * A display value: one decimal from 10 up, three below, and an exponent below 0,01 or from 10⁵,
 * with a decimal comma and a real minus sign.
 */
export function formatDisplay(value: number): string {
  return roundedNumber(
    value,
    value !== 0 && (Math.abs(value) < 0.01 || Math.abs(value) >= 1e5),
  );
}

/**
 * A number to two decimals, of its mantissa when `exponential`, with a decimal comma and real minus
 * signs. Trailing zeros go, so 300 K reads 300 and not 300,00.
 */
function roundedNumber(value: number, exponential: boolean): string {
  if (value === 0) return "0";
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
}

/** Whether a value in display units is outside what real samples give. */
export function isUnusual(role: CheckedRole, display: number): boolean {
  const { min, max } = PLAUSIBLE[role];
  const size = role === "temperature" ? display : Math.abs(display);
  return size < min || size > max;
}

export interface CheckedValue {
  role: CheckedRole;
  /** In display units. */
  value: number;
  unusual: boolean;
}

/** A role's first-row SI value in display units, with whether it looks like another unit. */
export function checkValue(role: CheckedRole, si: number): CheckedValue {
  const value = si * DISPLAY_UNITS[role].factor;
  return { role, value, unusual: isUnusual(role, value) };
}

/**
 * A number as the file writes it, to two decimals: in its exponent form when the file uses one, or
 * when two decimals would show nothing of it. Text that is not a number stays as written.
 */
export function writtenNumber(written: string): string {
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
}

/**
 * One value of the first row: as the file writes it in the unit chosen, then in familiar units
 * where those differ, as "S −2,458e−4 V/K = −245,8 µV/K".
 */
export function checkedText(
  symbol: string,
  written: string,
  unit: string,
  checked: CheckedValue,
): string {
  const familiar = `${formatDisplay(checked.value)} ${DISPLAY_UNITS[checked.role].unit}`;
  // In the familiar unit already, the number is the file's own, rounded.
  return unit === DISPLAY_UNITS[checked.role].unit
    ? `${symbol} ${writtenNumber(written)} ${unit}`
    : `${symbol} ${writtenNumber(written)} ${unit} = ${familiar}`;
}

/** The first-row check of a slot's data: its line, and whether a value looks like another unit. */
export function slotCheck(
  quantity: Quantity,
  entry: SessionData | undefined,
): { line: string; unusual: boolean } | null {
  const { firstRow, readAs } = entry ?? {};
  if (entry === undefined || firstRow === undefined || readAs === undefined)
    return null;
  const loaded = loadedAs(quantity, entry);
  const values = (["temperature", loaded] as const).flatMap((role) => {
    const column = columnOf(readAs, role);
    const si = column === undefined ? null : firstRow.si[column];
    const written = column === undefined ? undefined : firstRow.written[column];
    if (si === null || si === undefined || written === undefined) return [];
    const checked = checkValue(role, si);
    const symbol =
      role === "temperature" ? "T" : STRINGS.data.quantities[role].symbol;
    return [
      {
        checked,
        text: checkedText(
          symbol,
          written,
          STRINGS.data.units[unitOf(readAs, role)],
          checked,
        ),
      },
    ];
  });
  if (values.length === 0) return null;
  const unusual = values.some(({ checked }) => checked.unusual);
  return {
    line:
      STRINGS.data.firstRowCheck(values.map(({ text }) => text).join(" · ")) +
      (unusual ? STRINGS.data.unusualUnit : ""),
    unusual,
  };
}
