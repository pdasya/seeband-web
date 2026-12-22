/**
 * A request or answer as a report keeps it: its parameters, modes, codes and messages, without
 * the measured values. A report becomes a public GitHub issue, and the data may be unpublished.
 *
 * Every list of numbers (points, curves, columns) becomes the count of its values, as do the
 * nested lists of a table's rows; a file's text, and the cells of a parsed table as written,
 * become their lengths. What is left says what the app asked and what came back.
 */

// The text of a file, and a parsed table's cells as the file writes them.
const TEXT_KEYS = new Set(["text", "preview_text"]);

const isNumberList = (value: unknown[]): boolean =>
  value.length > 0 &&
  value.every(
    (item) =>
      item === null ||
      typeof item === "number" ||
      (Array.isArray(item) && isNumberList(item)),
  );

const redacted = (value: unknown, key: string | null): unknown => {
  if (key !== null && TEXT_KEYS.has(key) && value !== null) {
    return typeof value === "string"
      ? `[${String(value.length)} characters omitted]`
      : "[omitted]";
  }

  if (Array.isArray(value)) {
    return isNumberList(value)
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
