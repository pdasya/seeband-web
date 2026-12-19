import { QUANTITIES, type DataSource, type SessionData } from "@/session/store";
import { STRINGS } from "@/strings";

/** What the loaded data are called: a short name to show, and every file name in full. */
export interface SampleName {
  /** The file name without its extension, the part the files' names share, or each name. */
  name: string;
  /** Each file's name as written, or the demo's label, one to a line, for hover text. */
  full: string;
}

// A shared start shorter than this says nothing about the sample, as in "S_" and "Sb…".
const MIN_SHARED_LENGTH = 3;
// Names that are not one sample's show each, between these.
const NAME_SEPARATOR = " · ";
const SEPARATOR = /[\s._-]/;
// An extension: letters first, as "Fe2V0.95Al1.05" ends in a number, not in an extension.
const EXTENSION = /\.[A-Za-z][A-Za-z0-9]{0,4}$/;

/** A file's name without its extension, as "BCSO_858.csv" gives "BCSO_858". */
export function fileStem(name: string): string {
  const stem = name.trim().replace(EXTENSION, "");
  return stem === "" ? name.trim() : stem;
}

/**
 * The start that every name shares, ended where each name has a separator or ends, so that
 * "BCSO858_S" and "BCSO858_rho" share "BCSO858", while "BCSO858_S" and "BCSO859_rho" share
 * nothing that names a sample.
 */
function sharedStart(names: readonly string[]): string {
  const [first = [], ...rest] = names.map((name): string[] => [...name]);
  let length = first.length;
  for (const name of rest) {
    let index = 0;
    while (
      index < length &&
      index < name.length &&
      name[index] === first[index]
    )
      index += 1;
    length = index;
  }
  const atBoundary = (index: number) =>
    [first, ...rest].every(
      (name) => index === name.length || SEPARATOR.test(name[index] ?? ""),
    );
  while (length > 0 && !atBoundary(length)) length -= 1;
  return first
    .slice(0, length)
    .join("")
    .replace(/[\s._-]+$/, "");
}

function label(source: DataSource): string {
  return source.kind === "file" ? source.name : STRINGS.data.demoSource;
}

/**
 * The sample's name from the loaded data, in the order of the quantities: one file's name without
 * its extension, or the start that several files' names share up to a separator, as
 * "BCSO858_S.csv" and "BCSO858_rho.csv" give "BCSO858". Names that share no such start show each,
 * so that data from two samples never pass as one. Demo data give the demo's label, and no data
 * give null. The files' names are never changed.
 */
export function sampleName(
  data: Partial<
    Record<(typeof QUANTITIES)[number], Pick<SessionData, "source">>
  >,
): SampleName | null {
  const sources = QUANTITIES.flatMap((quantity) => {
    const source = data[quantity]?.source;
    return source === undefined ? [] : [source];
  });
  const labels = [...new Set(sources.map(label))].filter(
    (text) => text.trim() !== "",
  );
  const names = [
    ...new Set(
      sources.map((source) =>
        source.kind === "file"
          ? fileStem(source.name).normalize("NFC")
          : label(source),
      ),
    ),
  ].filter((name) => name !== "");
  if (names.length === 0) return null;
  const full = labels.join("\n");
  const fromFiles = sources.every((source) => source.kind === "file");
  const shared = fromFiles && names.length > 1 ? sharedStart(names) : "";
  const name =
    names.length === 1
      ? (names[0] ?? "")
      : [...shared].length >= MIN_SHARED_LENGTH
        ? shared
        : names.join(NAME_SEPARATOR);
  return { name, full };
}
