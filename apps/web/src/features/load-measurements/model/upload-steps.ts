import type { Dispatch, RefObject, SetStateAction } from "react";

import {
  columnOf,
  errorsAChoiceCanMend,
  failureMessage,
  fileWarnings,
  firstRowOf,
  initialRoles,
  issueMessage,
  isUnitDoubt,
  loadedAs,
  MEASUREMENT_STRINGS,
  noDataMessages,
  quantityFromName,
  type SessionData,
  unitDoubts,
  writtenRow,
} from "@entities/measurement";
import { type SessionState } from "@entities/session";
import {
  apiClient,
  type LoadedQuantity,
  type Quantity,
  type Schema,
  unwrap,
} from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { readFileText } from "@shared/lib/read-file";

import type { UploadState } from "./use-file-upload";

export const IDLE: UploadState = { status: "idle", warnings: [] };

export type ChoiceState = Extract<UploadState, { status: "choose" }>;
type SetUploadState = Dispatch<SetStateAction<UploadState>>;
type SetData = SessionState["setData"];
type Parsed = Schema<"ParseResponse">;
type Mapping = Schema<"ColumnRole">[];

type Issue = Parameters<typeof issueMessage>[0];

export const listedWarnings = (warnings: readonly Issue[]): string[] =>
  warnings.filter(({ code }) => !isUnitDoubt(code)).map(issueMessage);

export const nextSignal = (
  current: RefObject<AbortController | null>,
): AbortSignal => {
  current.current?.abort();
  const controller = new AbortController();
  current.current = controller;

  return controller.signal;
};

/** What was read from a file's text, as the session keeps it. */
const readEntry = ({
  quantity,
  name,
  text,
  parsed,
  measurement,
}: {
  quantity: Quantity;
  name: string;
  text: string;
  parsed: Parsed;
  measurement: Schema<"MeasurementResponse">;
}): SessionData => ({
  measurement,
  source: { kind: "file", name },
  extrapolated: false,
  text,
  readAs: parsed.mapping,
  unitDoubts: unitDoubts(
    parsed.warnings,
    columnOf(parsed.mapping, loadedAs(quantity, { measurement })),
  ),
  firstRow: firstRowOf(parsed),
});

const belowZeroOf = (parsed: Parsed): ChoiceState["belowZero"] => {
  const codes = new Set(parsed.errors.map(({ code }) => code));

  if (codes.has("negative_resistivity")) {
    return "resistivity";
  }

  return codes.has("non_positive_conductivity") ? "conductivity" : null;
};

const columnChoice = ({
  name,
  text,
  parsed,
  expected,
}: {
  name: string;
  text: string;
  parsed: Parsed;
  expected: LoadedQuantity;
}): ChoiceState => {
  const named = quantityFromName(name);

  return {
    status: "choose",
    name,
    text,
    columns: parsed.column_count,
    rows: parsed.row_count,
    firstRow: writtenRow(parsed, 0) ?? [],
    roles: initialRoles(parsed.column_count),
    units: Array.from({ length: parsed.column_count }, () => null),
    named: named === expected ? null : named,
    belowZero: belowZeroOf(parsed),
    mismatch: parsed.warnings.some(({ code }) => code === "header_mismatch"),
    fileWarnings: fileWarnings(parsed.warnings).map(issueMessage),
    problems: [],
    applying: false,
  };
};

/**
 * Reads a chosen file into the slot, or asks for its columns. True while it waits for the user's
 * choice, which keeps the file counted as on its way.
 */
export const readUpload = async ({
  file,
  signal,
  quantity,
  expected,
  setState,
  setData,
}: {
  file: File;
  signal: AbortSignal;
  quantity: Quantity;
  expected: LoadedQuantity;
  setState: SetUploadState;
  setData: SetData;
}): Promise<boolean> => {
  const text = await readFileText(file);

  if (signal.aborted) {
    return false;
  }
  const parsed = await unwrap(
    apiClient.POST("/api/parse", { body: { text, expected }, signal }),
  );

  if (signal.aborted) {
    return false;
  }

  // The API leaves `headers` out where no header matches, as its contract says.
  if (parsed.headers == null && errorsAChoiceCanMend(parsed.errors)) {
    setState(columnChoice({ name: file.name, text, parsed, expected }));

    return true;
  }
  const measurement = parsed.measurements[quantity];

  if (parsed.errors.length > 0 || measurement === undefined) {
    setState({
      status: "failed",
      name: file.name,
      errors: noDataMessages(parsed.errors, parsed.warnings),
    });

    return false;
  }
  setData(
    quantity,
    readEntry({ quantity, name: file.name, text, parsed, measurement }),
  );
  setState({ status: "idle", warnings: listedWarnings(parsed.warnings) });

  return false;
};

/** Another slot with a file of its own on the way would write over this one later. */
export const slotProblem = (
  target: Quantity,
  quantity: Quantity,
  session: SessionState,
): string | null => {
  if (target === quantity) {
    return null;
  }
  const { data: text } = MEASUREMENT_STRINGS;
  const title = SHARED_STRINGS.data.quantities[target].title;

  if (session.slotsReading.includes(target)) {
    return text.slotBusy(title);
  }

  return session.data[target] !== undefined ? text.slotTaken(title) : null;
};

/** Reads the file again with the user's columns. True once the slot holds its data. */
export const applyMapping = async ({
  choice,
  target,
  quantity,
  mapping,
  signal,
  setState,
  setData,
}: {
  choice: ChoiceState;
  target: Quantity;
  quantity: Quantity;
  mapping: Mapping;
  signal: AbortSignal;
  setState: SetUploadState;
  setData: SetData;
}): Promise<boolean> => {
  const parsed = await unwrap(
    apiClient.POST("/api/parse", {
      body: { text: choice.text, mapping },
      signal,
    }),
  );

  if (signal.aborted) {
    return false;
  }
  const measurement = parsed.measurements[target];

  if (parsed.errors.length > 0 || measurement === undefined) {
    setState({
      ...choice,
      applying: false,
      problems: noDataMessages(parsed.errors, parsed.warnings),
    });

    return false;
  }
  const entry = readEntry({
    quantity: target,
    name: choice.name,
    text: choice.text,
    parsed,
    measurement,
  });
  setData(target, {
    measurement: entry.measurement,
    source: entry.source,
    extrapolated: entry.extrapolated,
    text: entry.text,
    mapping,
    readAs: entry.readAs,
    unitDoubts: entry.unitDoubts,
    firstRow: entry.firstRow,
  });
  setState(
    target === quantity
      ? {
          status: "idle",
          warnings: [
            ...new Set([
              ...choice.fileWarnings,
              ...listedWarnings(parsed.warnings),
            ]),
          ],
        }
      : IDLE,
  );

  return true;
};

const rereadFailed = (setState: SetUploadState, failures: string[]): void => {
  setState((previous) =>
    previous.status === "idle"
      ? { ...previous, rereading: false, failures }
      : previous,
  );
};

/** Reads the slot's file again in the units chosen, as other data the user has not confirmed. */
export const rereadInUnits = async ({
  entry,
  mapping,
  quantity,
  signal,
  setState,
  setData,
}: {
  entry: SessionData;
  mapping: Mapping;
  quantity: Quantity;
  signal: AbortSignal;
  setState: SetUploadState;
  setData: SetData;
}): Promise<void> => {
  try {
    const parsed = await unwrap(
      apiClient.POST("/api/parse", {
        body: { text: entry.text, mapping },
        signal,
      }),
    );

    if (signal.aborted) {
      return;
    }
    const measurement = parsed.measurements[quantity];

    if (parsed.errors.length > 0 || measurement === undefined) {
      rereadFailed(setState, noDataMessages(parsed.errors, parsed.warnings));

      return;
    }
    setData(quantity, {
      ...entry,
      // Values in another unit are other data, which the user has not confirmed.
      unitConfirmed: undefined,
      // Values read again are as written: a flip of the old ones does not carry over.
      signFlipped: undefined,
      measurement,
      mapping,
      readAs: parsed.mapping,
      unitDoubts: unitDoubts(
        parsed.warnings,
        columnOf(parsed.mapping, loadedAs(quantity, { measurement })),
      ),
      firstRow: firstRowOf(parsed),
    });
    setState({ status: "idle", warnings: listedWarnings(parsed.warnings) });
  } catch (error) {
    if (!signal.aborted) {
      rereadFailed(setState, [failureMessage(error)]);
    }
  }
};
