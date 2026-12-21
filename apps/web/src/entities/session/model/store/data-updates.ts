import type {
  DataMode,
  InterpolatedQuantities,
  InterpolationFailureReason,
  SessionData,
} from "@entities/measurement/@x/session";
import type { Quantity } from "@shared/api";

import { filesToKeep, withoutOldResult, withoutValues } from "./helpers";
import type { SessionState } from "./types";

export interface InterpolationAnswer {
  values: InterpolatedQuantities;
  failed: readonly Quantity[];
  failure: string | null;
  failureReasons: Partial<Record<Quantity, InterpolationFailureReason>>;
}

// The server reads the file as written; a sign the user flipped is flipped here.
const withFlippedSigns = (
  state: SessionState,
  values: InterpolatedQuantities,
): InterpolatedQuantities =>
  Object.fromEntries(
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
  );

export const interpolationFinished = (
  state: SessionState,
  { values, failed, failure, failureReasons }: InterpolationAnswer,
): Partial<SessionState> => ({
  interpolation: {
    ...state.interpolation,
    loading: false,
    values: withFlippedSigns(state, values),
    failed,
    failureReasons,
    failure,
  },
});

export const dataModeSet = (
  state: SessionState,
  mode: DataMode,
): SessionState | Partial<SessionState> =>
  state.dataMode === mode
    ? state
    : {
        dataMode: mode,
        data: state.otherSource?.data ?? {},
        singleFile: state.otherSource?.singleFile ?? null,
        otherSource: filesToKeep(state),
        interpolation: withoutValues(state.interpolation),
        fit: withoutOldResult(state.fit),
      };

/** New data make interpolated values and a former result out of date. */
export const withData = (
  state: SessionState,
  data: SessionState["data"],
): Partial<SessionState> => ({
  data,
  interpolation: withoutValues(state.interpolation),
  fit: withoutOldResult(state.fit),
});

export const signFlipped = (
  state: SessionState,
  quantity: Quantity,
): SessionState | Partial<SessionState> => {
  const entry = state.data[quantity];

  if (entry === undefined) {
    return state;
  }
  const flipped: SessionData = {
    ...entry,
    measurement: {
      ...entry.measurement,
      values: entry.measurement.values.map((value) => -value),
    },
    signFlipped: entry.signFlipped !== true,
  };

  return withData(state, { ...state.data, [quantity]: flipped });
};

export const unitConfirmed = (
  state: SessionState,
  quantity: Quantity,
): SessionState | Partial<SessionState> => {
  const entry = state.data[quantity];

  return entry === undefined
    ? state
    : {
        data: {
          ...state.data,
          [quantity]: { ...entry, unitConfirmed: true },
        },
      };
};

export const dataRemoved = (
  state: SessionState,
  quantity: Quantity,
): Partial<SessionState> =>
  withData(
    state,
    Object.fromEntries(
      Object.entries(state.data).filter(([name]) => name !== quantity),
    ),
  );
