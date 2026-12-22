import type { Schema } from "@seeband/api-client";
import type { StateCreator } from "zustand";

import type { ModelSettings, Selection } from "@entities/fit-model/@x/session";

import { carryParameters } from "../carry";
import { selectionChange, withoutMode, withoutOldResult } from "./helpers";
import {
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
  setParameters: (
    fitMode: string,
    values: Record<string, number>,
    replaceable?: readonly string[],
  ) => void;
  setParameter: (fitMode: string, name: string, value: number) => void;
  resetParameters: (fitMode: string) => void;
  setCustomBounds: (
    fitMode: string,
    parameter: string,
    bounds: FitBounds | null,
  ) => void;
  clearCustomBounds: (fitMode: string) => void;
  setHeld: (
    fitMode: string,
    parameter: string,
    held: boolean,
    defaults?: readonly string[],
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
  setParameters: (fitMode, values, replaceable = []) => {
    set((state) => parametersSet(state, fitMode, values, replaceable));
  },
  setParameter: (fitMode, name, value) => {
    set((state) => parameterSet(state, fitMode, name, value));
  },
  setCustomBounds: (fitMode, parameter, bounds) => {
    set((state) => customBoundsSet(state, fitMode, parameter, bounds));
  },
  setHeld: (fitMode, parameter, held, defaults = []) => {
    set((state) => heldSet(state, { fitMode, parameter, held, defaults }));
  },
  acceptAssumptions: (fitMode, key) => {
    set((state) => ({
      acceptedAssumptions: { ...state.acceptedAssumptions, [fitMode]: key },
    }));
  },
  clearCustomBounds: (fitMode) => {
    set((state) => ({
      customBounds: withoutMode(state.customBounds, fitMode),
      fit: withoutOldResult(state.fit),
    }));
  },
  resetParameters: (fitMode) => {
    set((state) => parametersReset(state, fitMode));
  },
});
