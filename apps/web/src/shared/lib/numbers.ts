/** Decimal comma whatever the region; files and the API keep points, as this is only for people. */
export const withDecimalComma = (number: string): string =>
  number.replace(".", ",");

export const formatNumber = (value: number): string =>
  withDecimalComma(String(value));

const NUMBER = /^[+-]?(\d+([.,]\d*)?|[.,]\d+)([eE][+-]?\d+)?$/;

export const parseNumber = (text: string): number | null => {
  const trimmed = text.trim().replace("−", "-");

  if (!NUMBER.test(trimmed)) {
    return null;
  }
  const value = Number(trimmed.replace(",", "."));

  return Number.isFinite(value) ? value : null;
};
