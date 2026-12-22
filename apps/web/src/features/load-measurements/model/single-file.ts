import {
  columnOf,
  failureMessage,
  firstRowOf,
  loadedAs,
  requestMapping,
  type SessionData,
  type Unit,
  unitDoubts,
} from "@entities/measurement";
import { useSessionStore } from "@entities/session";
import {
  apiClient,
  QUANTITIES,
  type Quantity,
  type Schema,
  unwrap,
} from "@shared/api";
import { readFileText } from "@shared/lib/read-file";

// Stops the request itself, so that a cancelled or replaced read uses nothing more on the server.
let current: AbortController | null = null;

const stopCurrentRequest = (): AbortSignal => {
  current?.abort();
  current = new AbortController();

  return current.signal;
};

const store = () => useSessionStore.getState();

const clearData = () => {
  for (const quantity of QUANTITIES) {
    store().removeData(quantity);
  }
};

const readFrom = (entry: SessionData, quantity: Quantity) => {
  const role = loadedAs(quantity, entry);

  return entry.readAs?.find((item) => item.role === role);
};

const sameNumbers = (a: readonly number[], b: readonly number[]) =>
  a.length === b.length && a.every((value, index) => value === b[index]);

/** Read from the same column, in the same unit, as the same quantity. */
const readAlike = (
  before: SessionData,
  after: SessionData,
  quantity: Quantity,
): boolean => {
  const [was, is] = [readFrom(before, quantity), readFrom(after, quantity)];

  return (
    was?.column === is?.column &&
    was?.unit === is?.unit &&
    loadedAs(quantity, before) === loadedAs(quantity, after)
  );
};

/** New values, or the same read from another column or unit, need a new confirmation. */
const stillConfirmed = (
  before: SessionData | undefined,
  after: SessionData,
  quantity: Quantity,
): boolean => {
  if (before?.unitConfirmed !== true || before.text !== after.text) {
    return false;
  }

  return (
    readAlike(before, after, quantity) &&
    sameNumbers(before.measurement.values, after.measurement.values) &&
    sameNumbers(
      before.measurement.temperature_k,
      after.measurement.temperature_k,
    )
  );
};

const applyTable = (
  name: string,
  text: string,
  table: Schema<"ParseResponse">,
  before: Partial<Record<Quantity, SessionData>> = {},
) => {
  for (const quantity of QUANTITIES) {
    const measurement = table.measurements[quantity];

    if (measurement === undefined) {
      store().removeData(quantity);
    } else {
      const entry: SessionData = {
        measurement,
        source: { kind: "file", name },
        extrapolated: false,
        text,
        readAs: table.mapping,
        unitDoubts: unitDoubts(
          table.warnings,
          columnOf(table.mapping, loadedAs(quantity, { measurement })),
        ),
        firstRow: firstRowOf(table),
      };
      store().setData(quantity, {
        ...entry,
        unitConfirmed: stillConfirmed(before[quantity], entry, quantity)
          ? true
          : undefined,
      });
    }
  }
};

/** The API keeps nothing between calls; old data go first, as a fit would not match the screen. */
const read = async (
  name: string,
  text: string,
  mapping: Schema<"ColumnRole">[] | null,
  table: Schema<"ParseResponse"> | null,
) => {
  const request = store().startSingleFile({
    name,
    text,
    mapping: mapping ?? [],
    table,
  });
  // A change of one column keeps what the user confirmed about the others, if they read the same.
  const before = mapping === null ? {} : { ...store().data };
  clearData();
  const signal = stopCurrentRequest();
  const body: Schema<"ParseRequest"> =
    mapping === null ? { text } : { text, mapping };
  try {
    const parsed = await unwrap(apiClient.POST("/api/parse", { body, signal }));

    if (store().singleFile?.request === request) {
      store().finishSingleFile(parsed);
      applyTable(name, text, parsed, before);
    }
  } catch (error) {
    if (store().singleFile?.request === request) {
      store().failSingleFile(failureMessage(error));
    }
  }
};

export const loadSingleFile = async (file: File) => {
  // This takes the place of anything before it now, so that a read of a slow file cannot come back
  // after a removal, a change of source or a newer file.
  const request = store().startSingleFile({
    name: file.name,
    text: "",
    mapping: [],
    table: null,
  });
  clearData();
  let text: string;
  try {
    text = await readFileText(file);
  } catch (error) {
    if (store().singleFile?.request === request) {
      store().failSingleFile(failureMessage(error));
    }

    return;
  }

  if (store().singleFile?.request === request) {
    await read(file.name, text, null, null);
  }
};

export const failSingleFile = (message: string) => {
  clearData();
  store().startSingleFile({ name: "", text: "", mapping: [], table: null });
  store().failSingleFile(message);
};

/** A new role starts in the header's unit, or SI, as a unit belongs to its quantity. */
export const assignColumn = async (
  column: number,
  role: Schema<"ColumnRole">["role"] | null,
) => {
  const current = store().singleFile;

  if (current === null) {
    return;
  }
  const others = requestMapping(current.mapping).filter(
    (item) => item.column !== column,
  );
  const mapping = role === null ? others : [...others, { column, role }];
  await read(current.name, current.text, mapping, current.table);
};

export const chooseUnit = async (column: number, unit: Unit) => {
  const current = store().singleFile;

  if (current === null) {
    return;
  }
  // Only units a user chose go again, so that a column read in SI by default stays marked so.
  const mapping = requestMapping(current.mapping).map((item) =>
    item.column === column ? { ...item, unit } : item,
  );
  await read(current.name, current.text, mapping, current.table);
};

export const removeSingleFile = () => {
  stopCurrentRequest();
  clearData();
  store().clearSingleFile();
};
