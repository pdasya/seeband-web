import type { StateCreator } from "zustand";

import type { SessionTracker } from "./tracker";
import {
  type FermiEnergyNotes,
  INITIAL_INTERPOLATION,
  type Restored,
  type RestoredFrom,
  type RestoredSession,
  type SessionState,
} from "./types";

export interface RestoreSlice {
  restored: Restored | null;
  /** What the change from E_F to μ altered in the restored session, until a new fit. */
  fermiEnergyNotes: FermiEnergyNotes | null;

  restoreSession: (
    session: RestoredSession,
    from: RestoredFrom,
    notes?: FermiEnergyNotes | null,
  ) => void;
  restoredFitStale: () => void;
}

const restoredSingleFile = (
  file: RestoredSession["singleFile"],
): SessionState["singleFile"] =>
  file === null
    ? null
    : {
        ...file,
        loading: false,
        failure: null,
        request: 0,
      };

const restoredState = (
  state: SessionState,
  session: RestoredSession,
  from: RestoredFrom,
  notes: FermiEnergyNotes | null,
): Partial<SessionState> => ({
  data: session.data,
  dataMode: session.dataMode,
  singleFile: restoredSingleFile(session.singleFile),
  otherSource:
    session.otherSource === null
      ? null
      : {
          data: session.otherSource.data,
          singleFile: restoredSingleFile(session.otherSource.singleFile),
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
  fermiEnergyNotes: notes,
  restored: {
    ...from,
    result: session.result,
    request: session.request,
    stale: false,
  },
  runs: session.runs ?? [],
});

export const createRestoreSlice =
  (tracker: SessionTracker): StateCreator<SessionState, [], [], RestoreSlice> =>
  (set) => ({
    restored: null,
    fermiEnergyNotes: null,

    // Replaces the fields of every slice in one set(), so subscribers see one change.
    restoreSession: (session, from, notes = null) => {
      tracker.run += 1;
      tracker.fitMode = null;
      set((state) => restoredState(state, session, from, notes));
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
