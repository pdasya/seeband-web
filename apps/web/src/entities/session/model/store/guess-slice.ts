import type { Schema } from "@seeband/api-client";
import type { StateCreator } from "zustand";

import { conflictSeen, withoutOldResult } from "./helpers";
import type {
  GuessOutcome,
  GuessRecord,
  SessionState,
  SignConflictSeen,
} from "./types";

export interface GuessSlice {
  guessPending: boolean;
  hallSignConflict: SignConflictSeen | null;
  guess: GuessRecord | null;

  guessStarted: () => void;
  guessFinished: (
    outcome: GuessOutcome,
    model: string,
    measurement: Schema<"MeasurementResponse">,
  ) => void;
  guessDropped: () => void;
  guessApplied: (
    modes: readonly { fitMode: string; values: Record<string, number> }[],
    outcome: GuessOutcome,
    model: string,
    measurement: Schema<"MeasurementResponse">,
  ) => void;
}

export const createGuessSlice: StateCreator<
  SessionState,
  [],
  [],
  GuessSlice
> = (set) => ({
  guessPending: false,
  guess: null,
  hallSignConflict: null,

  guessStarted: () => {
    set({ guessPending: true, guess: null });
  },
  guessFinished: (outcome, model, measurement) => {
    set((state) => ({
      guessPending: false,
      hallSignConflict: conflictSeen(state, outcome, measurement),
      guess: {
        unchanged: { kind: "unchanged", warnings: outcome.warnings },
        outcome,
        model,
        measurement,
        parameters: state.parameters,
      },
    }));
  },
  guessDropped: () => {
    set({ guessPending: false, guess: null });
  },
  guessApplied: (modes, outcome, model, measurement) => {
    set((state) => {
      const parameters = { ...state.parameters };
      const guessedParameters = { ...state.guessedParameters };
      for (const { fitMode, values } of modes) {
        parameters[fitMode] = { ...parameters[fitMode], ...values };
        guessedParameters[fitMode] = {
          ...guessedParameters[fitMode],
          ...values,
        };
      }

      return {
        parameters,
        parameterEdits: state.parameterEdits + 1,
        guessedParameters,
        guessPending: false,
        hallSignConflict: conflictSeen(state, outcome, measurement),
        guess: {
          outcome,
          model,
          measurement,
          parameters,
          unchanged: { kind: "unchanged", warnings: outcome.warnings },
        },
        fit: withoutOldResult(state.fit),
      };
    });
  },
});
