import { useCallback, useEffect, useRef, useState } from "react";

import {
  chosenQuantity,
  columnOf,
  errorsAChoiceCanMend,
  failureMessage,
  fileWarnings,
  firstRowOf,
  initialRoles,
  issueMessage,
  isUnitDoubt,
  loadedAs,
  mappingOf,
  MEASUREMENT_STRINGS,
  noDataMessages,
  quantityFromName,
  requestMapping,
  type Role,
  type Unit,
  unitDoubts,
  withUnit,
  writtenRow,
} from "@entities/measurement";
import { useSessionStore } from "@entities/session";
import {
  apiClient,
  type LoadedQuantity,
  type Quantity,
  unwrap,
} from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { readFileText } from "@shared/lib/read-file";

export interface ColumnChoice {
  name: string;
  /** Kept to send again with the user's mapping, as the API keeps nothing. */
  text: string;
  columns: number;
  rows: number;
  firstRow: readonly string[];
  roles: readonly (Role | null)[];
  /** The unit chosen for each column, or null for SI. */
  units: readonly (Unit | null)[];
  named: LoadedQuantity | null;
  /** Values below 0 for ρ, or 0 and below for σ, which the slot's quantity cannot have. */
  belowZero: "resistivity" | "conductivity" | null;
  mismatch: boolean;
  fileWarnings: readonly string[];
  problems: readonly string[];
  applying: boolean;
}

export type UploadState =
  | {
      status: "idle";
      warnings: readonly string[];
      rereading?: boolean;
      failures?: readonly string[];
    }
  | { status: "loading"; name: string }
  | { status: "failed"; name: string; errors: readonly string[] }
  | ({ status: "choose" } & ColumnChoice);

const IDLE: UploadState = { status: "idle", warnings: [] };

type ChoiceState = Extract<UploadState, { status: "choose" }>;

type Issue = Parameters<typeof issueMessage>[0];

const listedWarnings = (warnings: readonly Issue[]): string[] =>
  warnings.filter(({ code }) => !isUnitDoubt(code)).map(issueMessage);

/**
 * The last chosen file counts, and a failed one clears the old data, which would pass for the new
 * file's. Values alone cannot tell ρ from S, so a headerless file waits for the user; `expected`
 * reads it as σ in place of ρ, which the server turns into 1/σ.
 */
export const useFileUpload = (
  quantity: Quantity,
  expected: LoadedQuantity = quantity,
) => {
  const setData = useSessionStore((state) => state.setData);
  const removeData = useSessionStore((state) => state.removeData);
  const readStarted = useSessionStore((state) => state.fileReadStarted);
  const readEnded = useSessionStore((state) => state.fileReadEnded);
  const [state, setState] = useState<UploadState>(IDLE);
  const current = useRef<AbortController | null>(null);
  // A file counts as on its way while it waits for a choice, so that the demo leaves it alone.
  const reading = useRef(false);
  const startRead = useCallback(() => {
    if (!reading.current) {
      reading.current = true;
      readStarted(quantity);
    }
  }, [quantity, readStarted]);
  const endRead = useCallback(() => {
    if (reading.current) {
      reading.current = false;
      readEnded(quantity);
    }
  }, [quantity, readEnded]);

  useEffect(
    () => () => {
      current.current?.abort();
      endRead();
    },
    [endRead],
  );

  const newRequest = () => {
    current.current?.abort();
    const controller = new AbortController();
    current.current = controller;

    return controller.signal;
  };

  const upload = useCallback(
    async (file: File) => {
      const signal = newRequest();
      setState({ status: "loading", name: file.name });
      removeData(quantity);
      startRead();
      let choosing = false;

      try {
        const text = await readFileText(file);

        if (signal.aborted) {
          return;
        }
        const parsed = await unwrap(
          apiClient.POST("/api/parse", { body: { text, expected }, signal }),
        );

        if (signal.aborted) {
          return;
        }

        // The API leaves `headers` out where no header matches, as its contract says.
        if (parsed.headers == null && errorsAChoiceCanMend(parsed.errors)) {
          const named = quantityFromName(file.name);
          const other = named === expected ? null : named;
          const codes = new Set(parsed.errors.map(({ code }) => code));
          const belowZero = codes.has("negative_resistivity")
            ? "resistivity"
            : codes.has("non_positive_conductivity")
              ? "conductivity"
              : null;
          choosing = true;
          setState({
            status: "choose",
            name: file.name,
            text,
            columns: parsed.column_count,
            rows: parsed.row_count,
            firstRow: writtenRow(parsed, 0) ?? [],
            roles: initialRoles(parsed.column_count),
            units: Array.from({ length: parsed.column_count }, () => null),
            named: other,
            belowZero,
            mismatch: parsed.warnings.some(
              ({ code }) => code === "header_mismatch",
            ),
            fileWarnings: fileWarnings(parsed.warnings).map(issueMessage),
            problems: [],
            applying: false,
          });

          return;
        }
        const measurement = parsed.measurements[quantity];

        if (parsed.errors.length > 0 || measurement === undefined) {
          setState({
            status: "failed",
            name: file.name,
            errors: noDataMessages(parsed.errors, parsed.warnings),
          });

          return;
        }
        setData(quantity, {
          measurement,
          source: { kind: "file", name: file.name },
          extrapolated: false,
          text,
          readAs: parsed.mapping,
          unitDoubts: unitDoubts(
            parsed.warnings,
            columnOf(parsed.mapping, loadedAs(quantity, { measurement })),
          ),
          firstRow: firstRowOf(parsed),
        });
        setState({
          status: "idle",
          warnings: listedWarnings(parsed.warnings),
        });
      } catch (error) {
        if (!signal.aborted) {
          setState({
            status: "failed",
            name: file.name,
            errors: [failureMessage(error)],
          });
        }
      } finally {
        // A newer file or a removal has taken over the count of an aborted one.
        if (!signal.aborted && !choosing) {
          endRead();
        }
      }
    },
    [endRead, expected, quantity, removeData, setData, startRead],
  );

  const applyChoice = useCallback(
    async (choice: ChoiceState) => {
      const target = chosenQuantity(choice.roles);

      if (target === null) {
        return;
      }
      const { data: text } = MEASUREMENT_STRINGS;
      const title = SHARED_STRINGS.data.quantities[target].title;
      const session = useSessionStore.getState();
      // Another slot with a file of its own on the way would write over this one later.
      const problem =
        target === quantity
          ? null
          : session.slotsReading.includes(target)
            ? text.slotBusy(title)
            : session.data[target] !== undefined
              ? text.slotTaken(title)
              : null;

      if (problem !== null) {
        setState({ ...choice, problems: [problem] });

        return;
      }
      const signal = newRequest();
      setState({ ...choice, applying: true, problems: [] });
      const mapping = mappingOf(choice.roles, choice.units);
      try {
        const parsed = await unwrap(
          apiClient.POST("/api/parse", {
            body: { text: choice.text, mapping },
            signal,
          }),
        );

        if (signal.aborted) {
          return;
        }
        const measurement = parsed.measurements[target];

        if (parsed.errors.length > 0 || measurement === undefined) {
          setState({
            ...choice,
            applying: false,
            problems: noDataMessages(parsed.errors, parsed.warnings),
          });

          return;
        }
        setData(target, {
          measurement,
          source: { kind: "file", name: choice.name },
          extrapolated: false,
          text: choice.text,
          mapping,
          readAs: parsed.mapping,
          unitDoubts: unitDoubts(
            parsed.warnings,
            columnOf(parsed.mapping, loadedAs(target, { measurement })),
          ),
          firstRow: firstRowOf(parsed),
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
        endRead();
      } catch (error) {
        if (!signal.aborted) {
          setState({
            ...choice,
            applying: false,
            problems: [failureMessage(error)],
          });
        }
      }
    },
    [endRead, quantity, setData],
  );

  const choose = useCallback(
    (change: (choice: ChoiceState) => ChoiceState): boolean => {
      if (state.status !== "choose" || state.applying) {
        return false;
      }
      const next = { ...change(state), problems: [] };
      setState(next);

      if (chosenQuantity(next.roles) === null) {
        return false;
      }
      void applyChoice(next);

      return true;
    },
    [applyChoice, state],
  );

  /** Choosing is the user's confirmation, so nothing is chosen for them. */
  const chooseRole = useCallback(
    (column: number, role: Role | null) =>
      choose((choice) => ({
        ...choice,
        roles: choice.roles.map((old, index) =>
          index === column ? role : old,
        ),
        units: choice.units.map((old, index) =>
          index === column ? null : old,
        ),
      })),
    [choose],
  );

  const chooseColumnUnit = useCallback(
    (column: number, unit: Unit) =>
      choose((choice) => ({
        ...choice,
        units: choice.units.map((old, index) =>
          index === column ? unit : old,
        ),
      })),
    [choose],
  );

  const retryChoice = useCallback(() => choose((choice) => choice), [choose]);

  const changeUnit = useCallback(
    async (role: Role, unit: Unit) => {
      const entry = useSessionStore.getState().data[quantity];

      if (entry?.readAs === undefined || reading.current) {
        return;
      }
      // Only units a user chose go again, so that one read in SI by default stays marked so: the
      // choices kept from before, or else those the answer says were chosen.
      const mapping = withUnit(
        entry.mapping ?? requestMapping(entry.readAs),
        role,
        unit,
      );
      const signal = newRequest();
      // Counted as on its way, and the selects wait, so that a second change cannot start from
      // the old units, and the demo leaves the slot alone.
      startRead();
      setState((previous) =>
        previous.status === "idle"
          ? { ...previous, rereading: true, failures: [] }
          : previous,
      );
      const failed = (failures: string[]) => {
        setState((previous) =>
          previous.status === "idle"
            ? { ...previous, rereading: false, failures }
            : previous,
        );
      };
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
          failed(noDataMessages(parsed.errors, parsed.warnings));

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
          failed([failureMessage(error)]);
        }
      } finally {
        if (!signal.aborted) {
          endRead();
        }
      }
    },
    [endRead, quantity, setData, startRead],
  );

  const remove = useCallback(() => {
    current.current?.abort();
    removeData(quantity);
    setState(IDLE);
    endRead();
  }, [endRead, quantity, removeData]);

  const fail = useCallback(
    (error: string) => {
      current.current?.abort();
      removeData(quantity);
      setState({ status: "failed", name: "", errors: [error] });
      endRead();
    },
    [endRead, quantity, removeData],
  );

  return {
    state,
    upload,
    chooseRole,
    chooseColumnUnit,
    retryChoice,
    changeUnit,
    remove,
    fail,
  };
};
