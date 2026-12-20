import type { Schema } from "@seeband/api-client";
import type { StateCreator } from "zustand";

import type { ModelSettings, Selection } from "@entities/fit-model/@x/session";

import { carriedNames, carryParameters } from "../carry";
import {
  noticeOf,
  selectionChange,
  withoutMode,
  withoutOldResult,
} from "./helpers";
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
    set((state) => {
      const { selection } = state;

      if (selection.model === model) {
        return state;
      }

      return {
        ...(modes === undefined
          ? {}
          : carryParameters(state, modes.from, modes.to)),
        carryNotice:
          modes === undefined || selection.model === null
            ? null
            : noticeOf(
                selection.model,
                carriedNames(state, modes.from, modes.to),
              ),
        savedModelSettings:
          selection.model === null
            ? state.savedModelSettings
            : {
                ...state.savedModelSettings,
                [selection.model]: {
                  fitMode: selection.fitMode,
                  scattering: selection.scattering,
                  band1Degeneracy: selection.band1Degeneracy,
                  band2Degeneracy: selection.band2Degeneracy,
                },
              },
        selection: { ...selection, ...settings, model },
        fit: withoutOldResult(state.fit),
      };
    });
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
    set((state) => ({
      parameters: { ...state.parameters, [fitMode]: values },
      parameterEdits: state.parameterEdits + 1,
      guessedParameters:
        replaceable.length === 0
          ? withoutMode(state.guessedParameters, fitMode)
          : {
              ...state.guessedParameters,
              [fitMode]: Object.fromEntries(
                replaceable.flatMap((name) =>
                  values[name] === undefined ? [] : [[name, values[name]]],
                ),
              ),
            },
      fit: withoutOldResult(state.fit),
    }));
  },
  setParameter: (fitMode, name, value) => {
    set((state) => ({
      guessedParameters: {
        ...state.guessedParameters,
        [fitMode]: Object.fromEntries(
          Object.entries(state.guessedParameters[fitMode] ?? {}).filter(
            ([parameter]) => parameter !== name,
          ),
        ),
      },
      parameters: {
        ...state.parameters,
        [fitMode]: { ...state.parameters[fitMode], [name]: value },
      },
      parameterEdits: state.parameterEdits + 1,
      fit: withoutOldResult(state.fit),
    }));
  },
  setCustomBounds: (fitMode, parameter, bounds) => {
    set((state) => {
      const kept = Object.entries(state.customBounds[fitMode] ?? {}).filter(
        ([name]) => name !== parameter,
      );

      return {
        customBounds: {
          ...state.customBounds,
          [fitMode]: Object.fromEntries(
            bounds === null ? kept : [...kept, [parameter, bounds]],
          ),
        },
        fit: withoutOldResult(state.fit),
      };
    });
  },
  setHeld: (fitMode, parameter, held, defaults = []) => {
    set((state) => {
      const kept = (state.held[fitMode] ?? defaults).filter(
        (name) => name !== parameter,
      );

      return {
        held: {
          ...state.held,
          [fitMode]: held ? [...kept, parameter] : kept,
        },
        fit: withoutOldResult(state.fit),
      };
    });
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
    set((state) => ({
      guessedParameters: withoutMode(state.guessedParameters, fitMode),
      customBounds: withoutMode(state.customBounds, fitMode),
      held: Object.fromEntries(
        Object.entries(state.held).filter(([name]) => name !== fitMode),
      ),
      parameters: Object.fromEntries(
        Object.entries(state.parameters).filter(([name]) => name !== fitMode),
      ),
      parameterResets: state.parameterResets + 1,
      parameterEdits: state.parameterEdits + 1,
      carryNotice: null,
      fit: withoutOldResult(state.fit),
    }));
  },
});
