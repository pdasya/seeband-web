import type { components } from "@seeband/api-client";

import type { ModelSettings } from "@session/store";
import { STRINGS } from "@strings";

type Schemas = components["schemas"];
export type ModelDescription = Schemas["ModelResponse"];
export type FitModeDescription = Schemas["FitModeResponse"];

export function defaultHeld(mode: FitModeDescription): string[] {
  return mode.parameters
    .filter((parameter) => parameter.held_by_default === true)
    .map(({ name }) => name);
}

export function heldOf(
  held: Readonly<Record<string, readonly string[]>>,
  mode: FitModeDescription,
): readonly string[] {
  return held[mode.id] ?? defaultHeld(mode);
}

/** A model's short name; Kane + parabolic names its bands in order, so the Kane one shows. */
function modelKey(
  id: string,
  bands?: readonly { shape?: "parabolic" | "kane" }[],
): string {
  return id === "kpb" && bands?.length === 2 && bands[1]?.shape === "kane"
    ? "kpbKaneSecond"
    : id;
}

export function modelLabel(
  id: string,
  bands?: readonly { shape?: "parabolic" | "kane" }[],
): string {
  const known: Record<string, string> = STRINGS.model.modelLabels;

  return known[modelKey(id, bands)] ?? id.toUpperCase();
}

export function modelName(
  id: string,
  bands?: readonly { shape?: "parabolic" | "kane" }[],
): string | null {
  const known: Record<string, string> = STRINGS.model.modelNames;

  return known[modelKey(id, bands)] ?? null;
}

// The design's first state. If a model goes, the first of the descriptions takes over.
const FIRST_MODEL = "dpb";
const FIRST_FIT_MODE = "dpb_s_rho";

export function firstModel(
  models: readonly ModelDescription[],
): ModelDescription | undefined {
  return models.find((model) => model.id === FIRST_MODEL) ?? models[0];
}

export function fitModeOf(
  model: ModelDescription | undefined,
  id: string | null,
): FitModeDescription | undefined {
  return model?.fit_modes.find((mode) => mode.id === id);
}

function usableMode(
  model: ModelDescription,
  id: string | null | undefined,
): FitModeDescription | undefined {
  const named = model.fit_modes.find((mode) => mode.id === id);

  return named !== undefined && !named.disabled ? named : undefined;
}

export function settingsFor(
  model: ModelDescription,
  wanted?: Partial<ModelSettings>,
): ModelSettings {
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
}

export function offersExplicitDpb(model: ModelDescription): boolean {
  return (
    model.id === "dpb" &&
    model.fit_modes.some((mode) =>
      mode.parameters.some((parameter) => parameter.name === "mass_ratio"),
    )
  );
}
