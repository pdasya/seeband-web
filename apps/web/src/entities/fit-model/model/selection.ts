import type { Schema } from "@shared/api";

import { FIT_MODEL_STRINGS } from "../config/strings";
import type { ModelSettings } from "./selection-state";

export const defaultHeld = (mode: Schema<"FitModeResponse">): string[] =>
  mode.parameters
    .filter((parameter) => parameter.held_by_default === true)
    .map(({ name }) => name);

export const heldOf = (
  held: Readonly<Record<string, readonly string[]>>,
  mode: Schema<"FitModeResponse">,
): readonly string[] => held[mode.id] ?? defaultHeld(mode);

/** A model's short name; Kane + parabolic names its bands in order, so the Kane one shows. */
const modelKey = (
  id: string,
  bands?: readonly { shape?: "parabolic" | "kane" }[],
): string =>
  id === "kpb" && bands?.length === 2 && bands[1]?.shape === "kane"
    ? "kpbKaneSecond"
    : id;

export const modelLabel = (
  id: string,
  bands?: readonly { shape?: "parabolic" | "kane" }[],
): string => {
  const known: Record<string, string> = FIT_MODEL_STRINGS.model.modelLabels;

  return known[modelKey(id, bands)] ?? id.toUpperCase();
};

export const modelName = (
  id: string,
  bands?: readonly { shape?: "parabolic" | "kane" }[],
): string | null => {
  const known: Record<string, string> = FIT_MODEL_STRINGS.model.modelNames;

  return known[modelKey(id, bands)] ?? null;
};

// The design's first state. If a model goes, the first of the descriptions takes over.
const FIRST_MODEL = "dpb";
const FIRST_FIT_MODE = "dpb_s_rho";

export const firstModel = (
  models: readonly Schema<"ModelResponse">[],
): Schema<"ModelResponse"> | undefined =>
  models.find((model) => model.id === FIRST_MODEL) ?? models[0];

export const fitModeOf = (
  model: Schema<"ModelResponse"> | undefined,
  id: string | null,
): Schema<"FitModeResponse"> | undefined =>
  model?.fit_modes.find((mode) => mode.id === id);

const usableMode = (
  model: Schema<"ModelResponse">,
  id: string | null | undefined,
): Schema<"FitModeResponse"> | undefined => {
  const named = model.fit_modes.find((mode) => mode.id === id);

  return named !== undefined && !named.disabled ? named : undefined;
};

export const settingsFor = (
  model: Schema<"ModelResponse">,
  wanted?: Partial<ModelSettings>,
): ModelSettings => {
  const mode =
    usableMode(model, wanted?.fitMode) ??
    usableMode(model, FIRST_FIT_MODE) ??
    // Every model starts in S + ρ, as DPB does, unless the user chose another mode for it.
    model.fit_modes.find(
      (candidate) =>
        !candidate.disabled &&
        candidate.quantities.length === 2 &&
        candidate.quantities.includes("seebeck") &&
        candidate.quantities.includes("resistivity"),
    ) ??
    model.fit_modes.find((candidate) => !candidate.disabled);
  const scattering =
    wanted?.scattering != null && mode?.scattering.includes(wanted.scattering)
      ? wanted.scattering
      : (mode?.default_scattering ?? null);

  return {
    fitMode: mode?.id ?? null,
    scattering,
    band1Degeneracy:
      mode?.degeneracy == null
        ? 1
        : (wanted?.band1Degeneracy ?? mode.degeneracy.band_1_default),
    band2Degeneracy:
      mode?.degeneracy == null
        ? 1
        : (wanted?.band2Degeneracy ?? mode.degeneracy.band_2_default),
  };
};

export const offersExplicitDpb = (model: Schema<"ModelResponse">): boolean =>
  model.id === "dpb" &&
  model.fit_modes.some((mode) =>
    mode.parameters.some((parameter) => parameter.name === "mass_ratio"),
  );
