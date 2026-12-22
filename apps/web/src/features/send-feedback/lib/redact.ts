/**
 * A request or answer as a report keeps it: its parameters, modes, codes and messages, without
 * the measured values. A report becomes a public GitHub issue, and the data may be unpublished.
 *
 * Every list that holds a number (points, curves, columns, a table's rows) becomes the count of
 * its values; a file's text, the cells of a parsed table as written and its column names, which
 * can name a sample, become their lengths; a doping sweep's `point`, the sample's own values at
 * its temperature, is left out. What is left says what the app asked and what came back. Ranges
 * of temperature and the results of a model (parameters, RMSE, χ²) stay, as they are not
 * measured values.
 */

// The text of a file, a parsed table's cells as the file writes them and its column names, and
// the measured values of a sweep's temperature.
const TEXT_KEYS = new Set(["text", "preview_text", "headers", "point"]);

const holdsNumbers = (value: unknown[]): boolean =>
  value.some(
    (item) =>
      typeof item === "number" || (Array.isArray(item) && holdsNumbers(item)),
  );

const redacted = (value: unknown, key: string | null): unknown => {
  if (key !== null && TEXT_KEYS.has(key) && value !== null) {
    return typeof value === "string"
      ? `[${String(value.length)} characters omitted]`
      : "[omitted]";
  }

  if (Array.isArray(value)) {
    return holdsNumbers(value)
      ? `[${String(value.length)} values omitted]`
      : value.map((item) => redacted(item, null));
  }

  if (typeof value === "object" && value !== null) {
    return Object.fromEntries(
      Object.entries(value).map(([name, item]) => [name, redacted(item, name)]),
    );
  }

  return value;
};

/** JSON without its data; anything else, which the API does not send, as its length only. */
export const redactBody = (body: string): string => {
  try {
    return JSON.stringify(redacted(JSON.parse(body) as unknown, null));
  } catch {
    return `[${String(body.length)} characters omitted]`;
  }
};
