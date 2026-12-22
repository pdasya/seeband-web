import {
  type editableParameters,
  explorationBounds,
} from "@entities/fit-model";
import type { Schema } from "@shared/api";

type Bounds = Schema<"BoundsInput">;
type Editable = ReturnType<typeof editableParameters>;

export interface BoundsPreset {
  parameter: Schema<"ParameterResponse">;
  preset: Bounds;
  defaults: Bounds;
}

/** The preset of each row, on the branch of the start where it bounds a signed mass. */
export const boundsPresets = (
  editable: Editable,
  starts: Readonly<Record<string, number>>,
): BoundsPreset[] =>
  editable.flatMap(({ parameter, bounds: defaults }) => {
    const preset = explorationBounds(
      parameter,
      starts[parameter.name] ?? parameter.core_range.default,
    );

    return preset === null ? [] : [{ parameter, preset, defaults }];
  });

export const isExploring = (
  presets: readonly BoundsPreset[],
  custom: Readonly<Record<string, Bounds>> | undefined,
): boolean =>
  presets.length > 0 &&
  presets.every(({ parameter, preset, defaults }) => {
    // A preset equal to the defaults is stored as no custom bounds.
    const bounds = custom?.[parameter.name] ?? defaults;

    return bounds.lower === preset.lower && bounds.upper === preset.upper;
  });

/** Bounds equal to the defaults are stored as none. */
export const storedBounds = (
  bounds: Bounds,
  defaults: Bounds,
): Bounds | null =>
  bounds.lower === defaults.lower && bounds.upper === defaults.upper
    ? null
    : bounds;
