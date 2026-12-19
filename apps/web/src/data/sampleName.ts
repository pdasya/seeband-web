import { QUANTITIES, type DataSource, type SessionData } from "@/session/store";
import { STRINGS } from "@/strings";

/** What the loaded data are called: a short name to show, and every file name in full. */
export interface SampleName {
  /** The file name without its extension, or the part that the files' names share. */
  name: string;
  /** Each file's name as written, or the demo's label, for hover text. */
  full: string;
}

// A shared start shorter than this says nothing about the sample, as in "S_" and "Sb…".
const MIN_SHARED_LENGTH = 3;

/** A file's name without its extension, as "BCSO_858.csv" gives "BCSO_858". */
export function fileStem(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(0, dot) : name;
}

function sharedStart(names: readonly string[]): string {
  const [first = "", ...rest] = names;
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
  // Without the separator that ends it, as "BCSO858_S" and "BCSO858_rho" share "BCSO858_".
  return first.slice(0, length).replace(/[\s._-]+$/, "");
}

function label(source: DataSource): string {
  return source.kind === "file" ? source.name : STRINGS.data.demoSource;
}

/**
 * The sample's name from the loaded files, in the order of the quantities: one file's name without
 * its extension, or the start that several files' names share, as "BCSO858_S.csv" and
 * "BCSO858_rho.csv" give "BCSO858". Names that share nothing give the first file's name. Demo
 * data give the demo's label, and no data give null. The files' names are never changed.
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
  const labels = [...new Set(sources.map(label))];
  const [first] = sources;
  if (first === undefined) return null;
  const full = labels.join(", ");
  if (first.kind === "demo") return { name: label(first), full };
  const stems = [
    ...new Set(
      sources.flatMap((source) =>
        source.kind === "file" ? [fileStem(source.name)] : [],
      ),
    ),
  ];
  const shared = stems.length > 1 ? sharedStart(stems) : "";
  const name =
    shared.length >= MIN_SHARED_LENGTH ? shared : fileStem(first.name);
  return { name, full };
}
