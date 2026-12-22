import type { SessionFile } from "@entities/session";

type SessionData = SessionFile["content"]["data"];

/** In place of a run's data that the copy already holds: the index in `dataSets`. */
interface SharedData {
  dataSet: number;
}

/**
 * The tab's copy of a session file, with each set of data once. An earlier run holds the data it
 * was fitted to, which are mostly the data still loaded, so ten runs on large files wrote the same
 * points eleven times and came near the browser's limit for the tab's storage.
 */
export interface PackedFile {
  file: SessionFile;
  dataSets: SessionData[];
}

const isShared = (value: unknown): value is SharedData =>
  typeof value === "object" &&
  value !== null &&
  Object.keys(value).length === 1 &&
  Number.isInteger((value as Partial<SharedData>).dataSet);

/** The same objects as the store's, so a run's data are found by identity, with no comparison. */
export const packFile = (file: SessionFile): PackedFile => {
  const { runs } = file.content;

  if (runs === undefined || runs.length === 0) {
    return { file, dataSets: [] };
  }
  const dataSets: SessionData[] = [file.content.data];
  const indexOf = new Map<SessionData, number>([[file.content.data, 0]]);
  const shared = (data: SessionData): SharedData => {
    let index = indexOf.get(data);

    if (index === undefined) {
      index = dataSets.length;
      dataSets.push(data);
      indexOf.set(data, index);
    }

    return { dataSet: index };
  };

  const { otherSource } = file.content;

  return {
    file: {
      ...file,
      content: {
        ...file.content,
        data: shared(file.content.data) as unknown as SessionData,
        // The other way of loading keeps its data here, and runs fitted with them point to them.
        otherSource:
          otherSource == null
            ? otherSource
            : {
                ...otherSource,
                data: shared(otherSource.data) as unknown as SessionData,
              },
        runs: runs.map((run) => ({
          ...run,
          data: shared(run.data) as unknown as SessionData,
        })),
      },
    },
    dataSets,
  };
};

/** The session file as it was, or null if a reference names no set, so the copy is not used. */
export const unpackFile = (packed: PackedFile): SessionFile | null => {
  const { file, dataSets } = packed;
  const resolve = (value: unknown): SessionData | null => {
    if (!isShared(value)) {
      return value as SessionData;
    }

    return dataSets[value.dataSet] ?? null;
  };
  const data = resolve(file.content.data);
  const { otherSource } = file.content;
  const otherData =
    otherSource == null ? undefined : resolve(otherSource.data);
  const runs = file.content.runs?.map((run) => ({
    ...run,
    data: resolve(run.data),
  }));

  if (
    data === null ||
    otherData === null ||
    runs?.some((run) => run.data === null) === true
  ) {
    return null;
  }

  return {
    ...file,
    content: {
      ...file.content,
      data,
      otherSource:
        otherSource == null || otherData === undefined
          ? otherSource
          : { ...otherSource, data: otherData },
      ...(runs === undefined
        ? {}
        : { runs: runs as NonNullable<SessionFile["content"]["runs"]> }),
    },
  };
};
