import { useState } from "react";

import { defaultHeld } from "@entities/fit-model";
import {
  ENERGY_IN_K,
  SESSION_STRINGS,
  type SessionState,
  useModels,
  useSessionStore,
} from "@entities/session";
import type { Schema } from "@shared/api";

import {
  csvFile,
  dataFile,
  derivedColumns,
  derivedRows,
  graphFile,
  parametersCsv,
  parametersFile,
  shortCsvFile,
  shortDataFile,
  zipEntries,
} from "../lib/export-files";
import { recordedHolds } from "../lib/run-record";
import { type ExportContents, exportContents } from "./export-contents";
import {
  calcOf,
  exportContext,
  type Models,
  sessionText,
  snapshotOf,
} from "./export-requests";

const { export: text } = SESSION_STRINGS;

type Energy = Schema<"ModelsResponse">["energy_display"];

// Long enough for a browser to take the file before its address is freed.
const RELEASE_AFTER_MS = 60_000;

export const download = (
  name: string,
  contents: string | Uint8Array<ArrayBuffer>,
  type = "text/plain;charset=utf-8",
): void => {
  const url = URL.createObjectURL(new Blob([contents], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.hidden = true;
  // In the page, and freed later, as Firefox and Safari can drop a download otherwise.
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => {
    URL.revokeObjectURL(url);
  }, RELEASE_AFTER_MS);
};

const inUse = (interpolation: SessionState["interpolation"]): boolean =>
  interpolation.enabled && !interpolation.loading;

const dataContents = (
  made: ExportContents,
  full: boolean,
  energy: Energy,
): string => {
  const { mode, state } = made;

  return full
    ? dataFile({
        header: made.header,
        mode,
        session: state,
        preFit: made.preFit,
        fitted: made.fit,
        extra: derivedColumns(
          made.allGraphs,
          (made.preFit ?? made.current.result)?.measured_points,
          energy,
          inUse(state.interpolation),
        ),
      })
    : shortDataFile({
        header: made.shortHeader,
        mode,
        session: state,
        curve: made.current,
        parameters: made.parameters,
      });
};

const csvContents = (made: ExportContents, full: boolean): string => {
  const { mode, state } = made;

  return full
    ? csvFile({
        header: made.header,
        mode,
        session: state,
        preFit: made.preFit,
        fitted: made.fit,
        extra: derivedRows(
          made.allGraphs,
          (made.preFit ?? made.current.result)?.measured_points,
          made.current.fitted,
        ),
      })
    : shortCsvFile({
        header: made.shortHeader,
        mode,
        session: state,
        curve: made.current,
        parameters: made.parameters,
      });
};

const zipContents = async (
  made: ExportContents,
  models: Models,
  energy: Energy,
): Promise<Uint8Array<ArrayBuffer>> => {
  const { header, mode, state, preFit, fit, graphs, missing } = made;
  const session = await sessionText(state, models).catch(() => null);
  const entries = zipEntries({
    header,
    mode,
    session: state,
    preFit,
    fitted: fit,
    parameters: parametersFile({
      header,
      mode,
      selection: state.selection,
      saved: state.parameters[mode.id],
      fit: state.fit,
      held: recordedHolds(state, mode.id, defaultHeld(mode)),
    }),
    graphs,
    energy,
    missing,
    drawn: { files: made.drawn, absent: made.notDrawn },
  });

  // Only a ZIP needs it, so it loads with the first one.
  const { strToU8, zipSync } = await import("fflate");

  return zipSync(
    Object.fromEntries(
      Object.entries({
        ...entries,
        ...(session === null ? {} : { [text.sessionFile]: session }),
      }).map(([name, contents]) => [name, strToU8(contents)]),
    ),
  ) as Uint8Array<ArrayBuffer>;
};

const downloadParameters = async ({
  build,
  name,
  full,
  type,
  models,
}: {
  build: typeof parametersFile;
  name: string;
  full: boolean;
  type: string | undefined;
  models: Models;
}): Promise<void> => {
  const now = snapshotOf(models);

  if (now !== null) {
    const curve = await calcOf(now.state, models).catch(
      () => "failed" as const,
    );
    const { state, mode, header, shortHeader } = await exportContext(now, {
      curve,
    });
    download(
      name,
      build({
        header: full ? header : shortHeader,
        mode,
        selection: state.selection,
        saved: state.parameters[mode.id],
        fit: state.fit,
        held: recordedHolds(state, mode.id, defaultHeld(mode)),
      }),
      type,
    );
  }
};

/** A drawn graph's header, from the state on screen and the issues of its curve. */
const graphHeader = async (
  models: Models,
  issues: readonly string[],
  coreVersion: string | undefined,
): Promise<readonly string[] | null> => {
  const now = snapshotOf(models);

  if (now === null) {
    return null;
  }
  const { header } = await exportContext(now, {
    derived: issues,
    coreVersions: [coreVersion],
  });

  return header;
};

const useRun = () => {
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setFailed(false);
    try {
      await work();
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };

  return { busy, failed, run };
};

interface Settings {
  models: Models;
  energy: Energy;
}

const downloadData = async (full: boolean, { models, energy }: Settings) => {
  const made = await exportContents({
    scope: full ? "full" : "short",
    models,
    energy,
  });

  if (made !== null) {
    download(text.dataFile, dataContents(made, full, energy));
  }
};

const downloadCsv = async (full: boolean, { models, energy }: Settings) => {
  const made = await exportContents({
    scope: full ? "full" : "short",
    models,
    energy,
  });

  if (made !== null) {
    download(text.csvFile, csvContents(made, full), "text/csv;charset=utf-8");
  }
};

const downloadZip = async ({ models, energy }: Settings) => {
  const made = await exportContents({ scope: "zip", models, energy });

  if (made !== null) {
    download(
      text.zipFile,
      await zipContents(made, models, energy),
      "application/zip",
    );
  }
};

/** Kept by the user only. */
const downloadSession = async (models: Models) => {
  const now = snapshotOf(models);
  download(
    text.sessionFile,
    await sessionText(now?.state ?? useSessionStore.getState(), models),
    "application/json;charset=utf-8",
  );
};

/** Asks the server for every curve, as the client calculates nothing. */
export const useExport = () => {
  const { data } = useModels();
  const energy = data?.energy_display ?? ENERGY_IN_K;
  const models = data?.models;
  const { busy, failed, run } = useRun();
  const settings = { models, energy };
  const parametersAs = (
    build: typeof parametersFile,
    name: string,
    full: boolean,
    type?: string,
  ) => run(() => downloadParameters({ build, name, full, type, models }));

  return {
    busy,
    failed,
    data: (full: boolean) => run(() => downloadData(full, settings)),
    csv: (full: boolean) => run(() => downloadCsv(full, settings)),
    zip: () => run(() => downloadZip(settings)),
    parameters: (full: boolean) =>
      parametersAs(parametersFile, text.parametersFile, full),
    parametersCsv: (full: boolean) =>
      parametersAs(
        parametersCsv,
        text.parametersCsvFile,
        full,
        "text/csv;charset=utf-8",
      ),
    session: () => run(() => downloadSession(models)),
    graph: ({
      name,
      temperatureK,
      curves,
      issues,
      coreVersion,
    }: {
      name: string;
      temperatureK: readonly number[];
      curves: readonly { name: string; values: readonly (number | null)[] }[];
      issues: readonly string[];
      coreVersion?: string | undefined;
    }) =>
      run(async () => {
        const header = await graphHeader(models, issues, coreVersion);

        if (header !== null) {
          download(
            text.graphFile(name),
            graphFile(header, temperatureK, curves, energy),
          );
        }
      }),
    drawn: (
      file: string,
      contents: (header: readonly string[]) => string,
      issues: readonly string[],
      coreVersion?: string,
    ) =>
      run(async () => {
        const header = await graphHeader(models, issues, coreVersion);

        if (header !== null) {
          download(file, contents(header), "text/csv;charset=utf-8");
        }
      }),
  };
};
