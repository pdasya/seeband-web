import {
  type Dispatch,
  type RefObject,
  type SetStateAction,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";

import {
  chosenQuantity,
  failureMessage,
  mappingOf,
  requestMapping,
  type Role,
  type Unit,
  withUnit,
} from "@entities/measurement";
import { type SessionState, useSessionStore } from "@entities/session";
import type { LoadedQuantity, Quantity } from "@shared/api";

import {
  applyMapping,
  type ChoiceState,
  IDLE,
  nextSignal,
  readUpload,
  rereadInUnits,
  slotProblem,
} from "./upload-steps";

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

/** A file counts as on its way while it waits for a choice, so that the demo leaves it alone. */
const useReadCount = (quantity: Quantity) => {
  const readStarted = useSessionStore((state) => state.fileReadStarted);
  const readEnded = useSessionStore((state) => state.fileReadEnded);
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

  return { reading, startRead, endRead };
};

/** Choosing is the user's confirmation, so nothing is chosen for them. */
const useColumnChoice = (
  state: UploadState,
  setState: Dispatch<SetStateAction<UploadState>>,
  applyChoice: (choice: ChoiceState) => Promise<void>,
) => {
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
    [applyChoice, setState, state],
  );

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

  return { chooseRole, chooseColumnUnit, retryChoice };
};

interface UploadSteps {
  quantity: Quantity;
  current: RefObject<AbortController | null>;
  setState: Dispatch<SetStateAction<UploadState>>;
  setData: SessionState["setData"];
  startRead: () => void;
  endRead: () => void;
}

const useUpload = (
  { quantity, current, setState, setData, startRead, endRead }: UploadSteps,
  expected: LoadedQuantity,
) => {
  const removeData = useSessionStore((state) => state.removeData);

  return useCallback(
    async (file: File) => {
      const signal = nextSignal(current);
      setState({ status: "loading", name: file.name });
      removeData(quantity);
      startRead();
      let choosing = false;

      try {
        choosing = await readUpload({
          file,
          signal,
          quantity,
          expected,
          setState,
          setData,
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
    [
      current,
      endRead,
      expected,
      quantity,
      removeData,
      setData,
      setState,
      startRead,
    ],
  );
};

const useApplyChoice = ({
  quantity,
  current,
  setState,
  setData,
  endRead,
}: UploadSteps) =>
  useCallback(
    async (choice: ChoiceState) => {
      const target = chosenQuantity(choice.roles);

      if (target === null) {
        return;
      }
      const problem = slotProblem(target, quantity, useSessionStore.getState());

      if (problem !== null) {
        setState({ ...choice, problems: [problem] });

        return;
      }
      const signal = nextSignal(current);
      setState({ ...choice, applying: true, problems: [] });
      const mapping = mappingOf(choice.roles, choice.units);
      try {
        const applied = await applyMapping({
          choice,
          target,
          quantity,
          mapping,
          signal,
          setState,
          setData,
        });

        if (applied) {
          endRead();
        }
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
    [current, endRead, quantity, setData, setState],
  );

const useChangeUnit = (
  { quantity, current, setState, setData, startRead, endRead }: UploadSteps,
  reading: RefObject<boolean>,
) =>
  useCallback(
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
      const signal = nextSignal(current);
      // Counted as on its way, and the selects wait, so that a second change cannot start from
      // the old units, and the demo leaves the slot alone.
      startRead();
      setState((previous) =>
        previous.status === "idle"
          ? { ...previous, rereading: true, failures: [] }
          : previous,
      );
      await rereadInUnits({
        entry,
        mapping,
        quantity,
        signal,
        setState,
        setData,
      });

      if (!signal.aborted) {
        endRead();
      }
    },
    [current, endRead, quantity, reading, setData, setState, startRead],
  );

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
  const [state, setState] = useState<UploadState>(IDLE);
  const current = useRef<AbortController | null>(null);
  const { reading, startRead, endRead } = useReadCount(quantity);

  useEffect(
    () => () => {
      current.current?.abort();
      endRead();
    },
    [endRead],
  );

  const steps = { quantity, current, setState, setData, startRead, endRead };
  const upload = useUpload(steps, expected);
  const applyChoice = useApplyChoice(steps);
  const { chooseRole, chooseColumnUnit, retryChoice } = useColumnChoice(
    state,
    setState,
    applyChoice,
  );
  const changeUnit = useChangeUnit(steps, reading);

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
