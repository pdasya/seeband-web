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
  type CarryNotice,
  type ChartTab,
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
  type SignConflictSeen,
} from "./store/types";

/**
 * In memory only, never persisted, as measurements must not be stored. No display text.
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
