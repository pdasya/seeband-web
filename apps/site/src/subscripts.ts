/** The app's `src/shared/lib/subscripts.tsx` reads them the same way. */
// With what comes before it, and no lookbehind, which Safari before 16.4 cannot read.
const SUBSCRIPT =
  /(^|[^\p{L}\p{N}_])(\p{L})_(\p{L}+|\p{N}+)(?![\p{L}\p{N}_])/gu;

const ESCAPES: Record<string, string> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
};

export function subscripts(text: string): string {
  return text
    .replace(/[&<>"]/g, (character) => ESCAPES[character] ?? character)
    .replace(SUBSCRIPT, "$1$2<sub>$3</sub>");
}

export function plainSubscripts(text: string): string {
  return text.replace(SUBSCRIPT, "$1$2$3");
}
