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

import { filesToKeep, withoutOldResult, withoutValues } from "./helpers";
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
      set((state) => ({
        interpolation: {
          ...state.interpolation,
          loading: false,
          // The server reads the file as written; a sign the user flipped is flipped here.
          values: Object.fromEntries(
            Object.entries(values).map(([quantity, result]) => [
              quantity,
              state.data[quantity as Quantity]?.signFlipped === true &&
              result !== undefined
                ? {
                    ...result,
                    values: result.values.map((value) =>
                      value === null ? null : -value,
                    ),
                  }
                : result,
            ]),
          ),
          failed,
          failureReasons,
          failure,
        },
      }));
    },
    setDataMode: (mode) => {
      set((state) =>
        state.dataMode === mode
          ? state
          : {
              dataMode: mode,
              data: state.otherSource?.data ?? {},
              singleFile: state.otherSource?.singleFile ?? null,
              otherSource: filesToKeep(state),
              interpolation: withoutValues(state.interpolation),
              fit: withoutOldResult(state.fit),
            },
      );
    },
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
    setData: (quantity, data) => {
      set((state) => ({
        data: { ...state.data, [quantity]: data },
        interpolation: withoutValues(state.interpolation),
        fit: withoutOldResult(state.fit),
      }));
    },
    flipSign: (quantity) => {
      set((state) => {
        const entry = state.data[quantity];

        if (entry === undefined) return state;
        const flipped: SessionData = {
          ...entry,
          measurement: {
            ...entry.measurement,
            values: entry.measurement.values.map((value) => -value),
          },
          signFlipped: entry.signFlipped !== true,
        };

        return {
          data: { ...state.data, [quantity]: flipped },
          interpolation: withoutValues(state.interpolation),
          fit: withoutOldResult(state.fit),
        };
      });
    },
    confirmUnit: (quantity) => {
      set((state) => {
        const entry = state.data[quantity];

        return entry === undefined
          ? state
          : {
              data: {
                ...state.data,
                [quantity]: { ...entry, unitConfirmed: true },
              },
            };
      });
    },
    removeData: (quantity) => {
      set((state) => {
        const data = Object.fromEntries(
          Object.entries(state.data).filter(([name]) => name !== quantity),
        );

        return {
          data,
          interpolation: withoutValues(state.interpolation),
          fit: withoutOldResult(state.fit),
        };
      });
    },
  });
