import { parseNumber } from "@shared/lib/numbers";

export const positiveOrNull = (text: string): number | null => {
  const number = parseNumber(text);

  return number !== null && number > 0 ? number : null;
};
