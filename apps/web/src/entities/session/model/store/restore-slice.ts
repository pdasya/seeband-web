import type { StateCreator } from "zustand";

import type { SessionTracker } from "./tracker";
import {
  INITIAL_INTERPOLATION,
  type Restored,
  type RestoredFrom,
  type RestoredSession,
  type SessionState,
} from "./types";

export interface RestoreSlice {
  restored: Restored | null;

  restoreSession: (session: RestoredSession, from: RestoredFrom) => void;
  restoredFitStale: () => void;
}

export const createRestoreSlice =
  (tracker: SessionTracker): StateCreator<SessionState, [], [], RestoreSlice> =>
  (set) => ({
    restored: null,

    // Replaces the fields of every slice in one set(), so subscribers see one change.
    restoreSession: (session, from) => {
      tracker.run += 1;
      tracker.fitMode = null;
      set((state) => ({
        data: session.data,
        dataMode: session.dataMode,
        singleFile:
          session.singleFile === null
            ? null
            : {
                ...session.singleFile,
                loading: false,
                failure: null,
                request: 0,
              },
        otherSource:
          session.otherSource === null
            ? null
            : {
                data: session.otherSource.data,
                singleFile:
                  session.otherSource.singleFile === null
                    ? null
                    : {
                        ...session.otherSource.singleFile,
                        loading: false,
                        failure: null,
                        request: 0,
                      },
              },
        chartPanels: session.chartPanels,
        selection: session.selection,
        parameters: session.parameters,
        guessedParameters: session.guessedParameters ?? {},
        customBounds: session.customBounds,
        held: session.held,
        // The user accepts the assumptions of a session file as of any other, before a fit.
        acceptedAssumptions: {},
        interpolation: {
          ...INITIAL_INTERPOLATION,
          enabled: session.interpolationEnabled,
        },
        fit:
          session.result === null
            ? { status: "idle" }
            : { status: "done", result: session.result },
        fitStartValues: session.fitStart.values,
        fitStartNet: session.fitStart.net,
        fitStartNumerical: session.fitStart.numerical,
        guess: null,
        guessPending: false,
        hallSignConflict: null,
        slotsReading: [],
        savedModelSettings: session.savedModelSettings,
        parameterResets: state.parameterResets + 1,
        parameterEdits: state.parameterEdits + 1,
        carryNotice: null,
        restored: {
          ...from,
          result: session.result,
          request: session.request,
          stale: false,
        },
        runs: session.runs ?? [],
      }));
    },
    restoredFitStale: () => {
      set((state) =>
        state.restored === null ||
        state.fit.status !== "done" ||
        state.fit.result !== state.restored.result
          ? {}
          : {
              fit: { status: "idle" },
              restored: { ...state.restored, stale: true },
            },
      );
    },
  });
