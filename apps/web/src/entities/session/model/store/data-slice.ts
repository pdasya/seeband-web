import type { Schema } from "@seeband/api-client";
import type { StateCreator } from "zustand";

import type {
  DataMode,
  InterpolatedQuantities,
  InterpolationFailureReason,
  InterpolationState,
  SessionData,
  SingleFile,
} from "@entities/measurement/@x/session";
import type { Quantity } from "@shared/api";

import {
  dataModeSet,
  dataRemoved,
  interpolationFinished,
  signFlipped,
  unitConfirmed,
  withData,
} from "./data-updates";
import { withoutOldResult } from "./helpers";
import type { SessionTracker } from "./tracker";
import {
  type DataSourceFiles,
  INITIAL_INTERPOLATION,
  type SessionState,
} from "./types";

export interface DataSlice {
  data: Partial<Record<Quantity, SessionData>>;
  dataMode: DataMode;
  singleFile: SingleFile | null;
  otherSource: DataSourceFiles | null;
  interpolation: InterpolationState;
  slotsReading: readonly Quantity[];

  flipSign: (quantity: Quantity) => void;
  setInterpolationEnabled: (enabled: boolean) => void;
  startInterpolation: () => void;
  stopInterpolation: () => void;
  finishInterpolation: (
    values: InterpolatedQuantities,
    failed: readonly Quantity[],
    failure?: string | null,
    failureReasons?: Partial<Record<Quantity, InterpolationFailureReason>>,
  ) => void;
  setDataMode: (mode: DataMode) => void;
  /** Returns the id of this request, so that a late answer to an older one can be ignored. */
  startSingleFile: (
    file: Pick<SingleFile, "name" | "text" | "mapping" | "table">,
  ) => number;
  finishSingleFile: (table: Schema<"ParseResponse">) => void;
  failSingleFile: (failure: string) => void;
  clearSingleFile: () => void;
  setData: (quantity: Quantity, data: SessionData) => void;
  removeData: (quantity: Quantity) => void;
  confirmUnit: (quantity: Quantity) => void;
  fileReadStarted: (quantity: Quantity) => void;
  fileReadEnded: (quantity: Quantity) => void;
}

type SetSession = Parameters<StateCreator<SessionState, [], [], DataSlice>>[0];

const interpolationActions = (
  set: SetSession,
): Pick<
  DataSlice,
  | "setInterpolationEnabled"
  | "startInterpolation"
  | "stopInterpolation"
  | "finishInterpolation"
> => ({
  setInterpolationEnabled: (enabled) => {
    set((state) => ({
      interpolation: { ...INITIAL_INTERPOLATION, enabled },
      fit: withoutOldResult(state.fit),
    }));
  },
  startInterpolation: () => {
    set((state) => ({
      interpolation: {
        ...state.interpolation,
        loading: true,
        failure: null,
      },
    }));
  },
  stopInterpolation: () => {
    set((state) =>
      state.interpolation.loading
        ? { interpolation: { ...state.interpolation, loading: false } }
        : state,
    );
  },
  finishInterpolation: (
    values,
    failed,
    failure = null,
    failureReasons = {},
  ) => {
    set((state) =>
      interpolationFinished(state, {
        values,
        failed,
        failure,
        failureReasons,
      }),
    );
  },
});

const singleFileActions = (
  set: SetSession,
  tracker: SessionTracker,
): Pick<
  DataSlice,
  "startSingleFile" | "finishSingleFile" | "failSingleFile" | "clearSingleFile"
> => ({
  startSingleFile: (file) => {
    tracker.lastRequest += 1;
    set({
      singleFile: {
        ...file,
        loading: true,
        failure: null,
        request: tracker.lastRequest,
      },
    });

    return tracker.lastRequest;
  },
  finishSingleFile: (table) => {
    set((state) =>
      state.singleFile === null
        ? state
        : {
            singleFile: {
              ...state.singleFile,
              table,
              mapping: table.mapping,
              loading: false,
            },
          },
    );
  },
  failSingleFile: (failure) => {
    set((state) =>
      state.singleFile === null
        ? state
        : { singleFile: { ...state.singleFile, loading: false, failure } },
    );
  },
  clearSingleFile: () => {
    set({ singleFile: null });
  },
});

export const createDataSlice =
  (tracker: SessionTracker): StateCreator<SessionState, [], [], DataSlice> =>
  (set) => ({
    data: {},
    dataMode: "separate",
    singleFile: null,
    otherSource: null,
    interpolation: INITIAL_INTERPOLATION,
    slotsReading: [],

    fileReadStarted: (quantity) => {
      set((state) => ({
        slotsReading: [
          ...state.slotsReading.filter((slot) => slot !== quantity),
          quantity,
        ],
      }));
    },
    fileReadEnded: (quantity) => {
      set((state) => ({
        slotsReading: state.slotsReading.filter((slot) => slot !== quantity),
      }));
    },
    ...interpolationActions(set),
    setDataMode: (mode) => {
      set((state) => dataModeSet(state, mode));
    },
    ...singleFileActions(set, tracker),
    setData: (quantity, data) => {
      set((state) => withData(state, { ...state.data, [quantity]: data }));
    },
    flipSign: (quantity) => {
      set((state) => signFlipped(state, quantity));
    },
    confirmUnit: (quantity) => {
      set((state) => unitConfirmed(state, quantity));
    },
    removeData: (quantity) => {
      set((state) => dataRemoved(state, quantity));
    },
  });
