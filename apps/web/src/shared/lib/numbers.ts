/** Decimal comma whatever the region; files and the API keep points, as this is only for people. */
export function withDecimalComma(number: string): string {
  return number.replace(".", ",");
}

export function formatNumber(value: number): string {
  return withDecimalComma(String(value));
}

const NUMBER = /^[+-]?(\d+([.,]\d*)?|[.,]\d+)([eE][+-]?\d+)?$/;

export function parseNumber(text: string): number | null {
  const trimmed = text.trim().replace("−", "-");

  if (!NUMBER.test(trimmed)) {
    return null;
  }
  const value = Number(trimmed.replace(",", "."));

  return Number.isFinite(value) ? value : null;
}
