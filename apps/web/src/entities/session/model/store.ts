import { create } from "zustand";

import { createDataSlice } from "./store/data-slice";
import { createFitSlice } from "./store/fit-slice";
import { createGuessSlice } from "./store/guess-slice";
import { createRestoreSlice } from "./store/restore-slice";
import { createSelectionSlice } from "./store/selection-slice";
import { createTracker } from "./store/tracker";
import type { SessionState } from "./store/types";
import { createViewSlice } from "./store/view-slice";

export {
  currentGuess,
  fitData,
  holdsFiles,
  isFitActive,
  readsFiles,
} from "./store/helpers";
export {
  type ChartTab,
  type FermiEnergyNotes,
  type FitData,
  type FitRun,
  type FitState,
  type GuessOutcome,
  type HallSignConflict,
  type IterationPoint,
  MAX_RUNS,
  type Restored,
  type RestoredSession,
  type SessionState,
} from "./store/types";

/**
 * Never sent to the server or written to disk by the app; the tab's own storage keeps a copy, which
 * the browser drops with the tab (`widgets/app-shell/model/use-tab-session.ts`). No display text.
 *
 * One store made of slices; the tracker holds what their actions share outside the state.
 */
export const createSessionStore = () =>
  create<SessionState>()((...api) => {
    const tracker = createTracker();

    return {
      ...createDataSlice(tracker)(...api),
      ...createSelectionSlice(...api),
      ...createGuessSlice(...api),
      ...createFitSlice(tracker)(...api),
      ...createViewSlice(...api),
      ...createRestoreSlice(tracker)(...api),
    };
  });

export const useSessionStore = createSessionStore();
