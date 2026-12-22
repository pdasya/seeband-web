import type { Schema } from "@seeband/api-client";
import type { StateCreator } from "zustand";

import type { ModelSettings, Selection } from "@entities/fit-model/@x/session";

import { carryParameters } from "../carry";
import { selectionChange } from "./helpers";
import {
  customBoundsCleared,
  customBoundsSet,
  heldSet,
  modelChosen,
  parameterSet,
  parametersReset,
  parametersSet,
} from "./selection-updates";
import {
  type CarryNotice,
  type FitBounds,
  INITIAL_SELECTION,
  type Modes,
  type SessionState,
} from "./types";

export interface SelectionSlice {
  selection: Selection;
  /** Per fit mode, in core units as the API takes them. */
  parameters: Record<string, Record<string, number>>;
  /** Values an automatic guess may replace, unlike values the user typed. */
  guessedParameters: Record<string, Record<string, number>>;
  parameterResets: number;
  /** Not bumped by a change of mode, so a pending guess can tell if its values still stand. */
  parameterEdits: number;
  carryNotice: CarryNotice | null;
  /** In core units. */
  customBounds: Record<string, Record<string, FitBounds>>;
  held: Record<string, readonly string[]>;
  /** Only the user sets it; a fit runs only while it equals the current `assumptionsKey`. */
  acceptedAssumptions: Record<string, string>;
  savedModelSettings: Record<string, ModelSettings>;

  chooseModel: (
    model: string,
    settings: ModelSettings,
    modes?: { from: Schema<"FitModeResponse">; to: Schema<"FitModeResponse"> },
  ) => void;
  setSelection: (selection: Partial<Selection>) => void;
  chooseFitMode: (
    selection: Partial<Selection>,
    from: Schema<"FitModeResponse">,
    to: Schema<"FitModeResponse">,
  ) => void;
  /**
   * The user's change of a value, bounds or hold, a fit's values, and Reset, also reach each other
   * mode of `modes` (the chosen model's) that takes them, so a later visit to a mode that sets the
   * parameter or lacks it cannot bring an older one back. `[]` keeps a change to `fitMode`.
   */
  setParameters: (
    fitMode: string,
    values: Record<string, number>,
    replaceable: readonly string[],
    modes: Modes,
  ) => void;
  setParameter: (
    fitMode: string,
    name: string,
    value: number,
    modes: Modes,
  ) => void;
  resetParameters: (fitMode: string, modes: Modes) => void;
  setCustomBounds: (
    fitMode: string,
    parameter: string,
    bounds: FitBounds | null,
    modes: Modes,
  ) => void;
  clearCustomBounds: (fitMode: string, modes: Modes) => void;
  /** A mode of `modes` with no holds of its own starts from its defaults. */
  setHeld: (
    fitMode: string,
    parameter: string,
    held: boolean,
    modes: Modes,
  ) => void;
  acceptAssumptions: (fitMode: string, key: string) => void;
}

export const createSelectionSlice: StateCreator<
  SessionState,
  [],
  [],
  SelectionSlice
> = (set) => ({
  selection: INITIAL_SELECTION,
  parameters: {},
  guessedParameters: {},
  parameterResets: 0,
  parameterEdits: 0,
  carryNotice: null,
  customBounds: {},
  held: {},
  acceptedAssumptions: {},
  savedModelSettings: {},

  chooseModel: (model, settings, modes) => {
    set((state) => modelChosen(state, model, settings, modes));
  },
  setSelection: (selection) => {
    set((state) => selectionChange(state, selection));
  },
  chooseFitMode: (selection, from, to) => {
    set((state) => ({
      ...carryParameters(state, from, to),
      ...selectionChange(state, selection),
      carryNotice: null,
    }));
  },
  setParameters: (fitMode, values, replaceable, modes) => {
    set((state) =>
      parametersSet(state, { fitMode, modes }, values, replaceable),
    );
  },
  setParameter: (fitMode, name, value, modes) => {
    set((state) => parameterSet(state, { fitMode, name, modes }, value));
  },
  setCustomBounds: (fitMode, parameter, bounds, modes) => {
    set((state) =>
      customBoundsSet(state, { fitMode, name: parameter, modes }, bounds),
    );
  },
  setHeld: (fitMode, parameter, held, modes) => {
    set((state) => heldSet(state, { fitMode, parameter, held, modes }));
  },
  acceptAssumptions: (fitMode, key) => {
    set((state) => ({
      acceptedAssumptions: { ...state.acceptedAssumptions, [fitMode]: key },
    }));
  },
  clearCustomBounds: (fitMode, modes) => {
    set((state) => customBoundsCleared(state, { fitMode, modes }));
  },
  resetParameters: (fitMode, modes) => {
    set((state) => parametersReset(state, { fitMode, modes }));
  },
});
