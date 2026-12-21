import {
  MEASUREMENT_STRINGS,
  type Role,
  type Unit,
  UNITS_OF,
} from "@entities/measurement";
import { SHARED_STRINGS } from "@shared/config";
import { formatNumber, withDecimalComma } from "@shared/lib/numbers";

const { data: text } = MEASUREMENT_STRINGS;

const formatValue = (
  value: number | null | undefined,
  isTemperature: boolean,
): string => {
  if (value === undefined || value === null) {
    return "";
  }

  return isTemperature
    ? formatNumber(value)
    : withDecimalComma(value.toExponential(3));
};

/** As written, and in SI from the server's conversion, so a user can find it in their file. */
export const valueInUnit = (
  written: string | undefined,
  si: number | null | undefined,
  role: Role,
  unit: Unit,
): string => {
  const isTemperature = role === "temperature";
  const shown = written ?? "";

  if (shown === "") {
    return "";
  }
  const siUnit = UNITS_OF[role][0];
  const inUnit = `${shown} ${SHARED_STRINGS.data.units[unit]}`;
  const converted = formatValue(si, isTemperature);

  return unit === siUnit || converted === ""
    ? inUnit
    : text.inSi(inUnit, `${converted} ${SHARED_STRINGS.data.units[siUnit]}`);
};
