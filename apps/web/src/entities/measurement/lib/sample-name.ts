import { QUANTITIES } from "@shared/api";

import { MEASUREMENT_STRINGS } from "../config/strings";
import type { DataSource, SessionData } from "../model/types";
import { isQuantityWord } from "./quantity-from-name";

export interface SampleName {
  name: string;
  full: string;
}

// A shared start shorter than this says nothing about the sample, as in "S_" and "Sb…".
const MIN_SHARED_LENGTH = 3;
const NAME_SEPARATOR = " · ";
const SEPARATOR = /[\s._-]/;
// An extension: letters first, as "Fe2V0.95Al1.05" ends in a number, not in an extension.
const EXTENSION = /\.[A-Za-z][A-Za-z0-9]{0,4}$/;

export const fileStem = (name: string): string => {
  const stem = name.trim().replace(EXTENSION, "");

  return stem === "" ? name.trim() : stem;
};

/**
 * "BCSO_858_S" and "BCSO_858_rho" share "BCSO_858"; "BCSO_858_S" and "BCSO_859_rho" share nothing.
 */
const sharedStart = (names: readonly string[]): string => {
  const split = names.map((name): string[] => [...name]);
  const [first = [], ...rest] = split;
  let length = first.length;
  for (const name of rest) {
    let index = 0;
    while (
      index < length &&
      index < name.length &&
      name[index] === first[index]
    ) {
      index += 1;
    }
    length = index;
  }
  const onlyQuantity = (name: readonly string[], index: number) =>
    index === name.length ||
    (SEPARATOR.test(name[index] ?? "") &&
      name
        .slice(index)
        .join("")
        .split(/[\s._-]+/)
        .filter((word) => word !== "")
        .every(isQuantityWord));
  while (length > 0 && !split.every((name) => onlyQuantity(name, length))) {
    length -= 1;
  }

  return first
    .slice(0, length)
    .join("")
    .replace(/[\s._-]+$/, "");
};

const label = (source: DataSource): string =>
  source.kind === "file" ? source.name : MEASUREMENT_STRINGS.data.demoSource;

/** Unrelated names show each, so two samples never pass as one; the names are never changed. */
export const sampleName = (
  data: Partial<
    Record<(typeof QUANTITIES)[number], Pick<SessionData, "source">>
  >,
): SampleName | null => {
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

  if (names.length === 0) {
    return null;
  }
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
};
