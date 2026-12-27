import type { Schema } from "@shared/api";
import { parseNumber } from "@shared/lib/numbers";

import { FIT_MODEL_STRINGS } from "../config/strings";
import type { Selection } from "./selection-state";

export const parameterSymbol = (name: string): string => {
  const known: Record<string, string> = FIT_MODEL_STRINGS.parameters.symbols;

  return known[name] ?? name;
};

/** The band that the sign of the SPB mass selects, from its core value, or none at 0. */
export const bandType = (
  parameter: Schema<"ParameterResponse">,
  value: number,
): { short: string; name: string; conduction: boolean } | null => {
  if (
    parameter.name !== "band_mass" ||
    !Number.isFinite(value) ||
    value === 0
  ) {
    return null;
  }

  return value > 0
    ? {
        short: FIT_MODEL_STRINGS.parameters.bandType.conduction,
        name: FIT_MODEL_STRINGS.parameters.bandType.conductionName,
        conduction: true,
      }
    : {
        short: FIT_MODEL_STRINGS.parameters.bandType.valence,
        name: FIT_MODEL_STRINGS.parameters.bandType.valenceName,
        conduction: false,
      };
};

/** A mode with no choice of scattering uses all its parameters, whatever they list. */
export const visibleParameters = (
  mode: Schema<"FitModeResponse">,
  scattering: string | null,
): Schema<"ParameterResponse">[] => {
  const chosen = scattering ?? mode.default_scattering;

  return parametersForScattering(mode, chosen).filter(
    (parameter) =>
      mode.scattering.length === 0 ||
      parameter.scattering.length === 0 ||
      (chosen != null && parameter.scattering.includes(chosen)),
  );
};

export const parametersForScattering = (
  mode: Schema<"FitModeResponse">,
  scattering: string | null | undefined,
): Schema<"ParameterResponse">[] => {
  const overrides = mode.parameter_overrides?.[scattering ?? ""] ?? [];

  return [
    ...new Map(
      [...mode.parameters, ...overrides].map((p) => [p.name, p]),
    ).values(),
  ];
};

export const editableParameters = (
  mode: Schema<"FitModeResponse">,
  scattering: string | null,
): {
  parameter: Schema<"ParameterResponse">;
  bounds: Schema<"BoundsInput">;
}[] =>
  visibleParameters(mode, scattering).flatMap((parameter) => {
    const { fit_bounds: bounds, role, bounds_editable: editable } = parameter;

    return role === "fitted" && editable && bounds != null
      ? [{ parameter, bounds }]
      : [];
  });

/**
 * In core units. Numerical allowances for a first look, not bounds for a sample; a signed mass
 * takes them on its start's branch, as a fit keeps that branch.
 */
export const explorationBounds = (
  parameter: Schema<"ParameterResponse">,
  start: number,
): Schema<"BoundsInput"> | null => {
  const preset = parameter.exploration_bounds;

  if (preset == null) {
    return null;
  }

  return parameter.exploration_by_branch === true && start < 0
    ? { lower: -preset.upper, upper: -preset.lower }
    : { lower: preset.lower, upper: preset.upper };
};

/**
 * The range a typed value may take, in display units: the control's, or for a fixed parameter with
 * a preset, such as the SPB mass, the preset's, of either sign where it bounds a magnitude.
 */
export const entryRange = (
  parameter: Schema<"ParameterResponse">,
): {
  minimum: number;
  maximum: number;
} => {
  const preset = parameter.exploration_bounds;
  const { minimum, maximum } = parameter.display_range;

  if (parameter.role !== "fixed" || preset == null) {
    return { minimum, maximum };
  }
  const lower =
    parameter.exploration_by_branch === true ? -preset.upper : preset.lower;

  return {
    minimum: Math.min(minimum, coreToDisplay(parameter, lower)),
    maximum: Math.max(maximum, coreToDisplay(parameter, preset.upper)),
  };
};

export const withCustomRange = (
  parameter: Schema<"ParameterResponse">,
  bounds: Schema<"BoundsInput"> | undefined,
): Schema<"ParameterResponse"> =>
  bounds === undefined
    ? parameter
    : {
        ...parameter,
        display_range: {
          ...parameter.display_range,
          minimum: coreToDisplay(parameter, bounds.lower),
          maximum: coreToDisplay(parameter, bounds.upper),
        },
      };

export type ParameterSelection = Pick<
  Selection,
  "parameterization" | "bandConfiguration"
> &
  Partial<Pick<Selection, "scattering">>;

/** The parameter that fills explicit DPB's bands. */
const LEVELS: Readonly<Record<string, string | undefined>> = {
  explicit_fermi_v1: "fermi_energy",
  explicit_potential_v1: "mu_300_k",
};

/** Every parameter in core units. Virgin E_F and μ starts follow the selected bands; stored values win. */
export const parameterValues = (
  mode: Schema<"FitModeResponse">,
  saved: Readonly<Record<string, number>> | undefined,
  selection?: ParameterSelection,
): Record<string, number> => {
  const values = Object.fromEntries(
    parametersForScattering(
      mode,
      selection?.scattering ?? mode.default_scattering,
    ).map((parameter) => [
      parameter.name,
      saved?.[parameter.name] ?? parameter.core_range.default,
    ]),
  );

  const level = LEVELS[selection?.parameterization ?? ""];

  if (level !== undefined && saved?.[level] === undefined) {
    const start = levelStart(level, mode, values, selection?.bandConfiguration);

    if (start !== undefined) {
      values[level] = start;
    }
  }

  return values;
};

const levelStart = (
  level: string,
  mode: Schema<"FitModeResponse">,
  values: Readonly<Record<string, number>>,
  configuration: ParameterSelection["bandConfiguration"],
): number | undefined => {
  const energy = mode.parameters.find(({ name }) => name === level);
  const offset =
    mode.band_2_edge == null ? undefined : values[mode.band_2_edge];

  if (energy === undefined || offset === undefined) {
    return undefined;
  }
  // Initial suggestions only: the server validates carrier populations and all fitted states.
  const scale = Math.abs(energy.core_range.default) || energy.core_range.step;
  const low = Math.min(0, offset);
  const high = Math.max(0, offset);

  return configuration === "cb_cb"
    ? low + scale
    : configuration === "vb_vb"
      ? high - scale
      : low - scale;
};

// As the core converts: dividing where a scale is a fraction, which keeps the last bit.
const scaled = (value: number, scale: number): number =>
  scale > 0 && scale < 1 ? value / Math.round(1 / scale) : value * scale;

export const coreToDisplay = (
  parameter: Schema<"ParameterResponse">,
  value: number,
): number => {
  const inControl =
    parameter.display_scale === parameter.fit_scale
      ? value
      : scaled(value, parameter.display_scale / parameter.fit_scale);

  return parameter.display_factor === 1
    ? inControl
    : inControl * parameter.display_factor;
};

/** Tidied, so 2.55 at display scale 0.01 gives 255 as the desktop sends, not 254.99999999999997. */
export const displayToCore = (
  parameter: Schema<"ParameterResponse">,
  value: number,
): number => {
  // Tidied as below, so that an energy shown in eV comes back to the same whole kelvin.
  const inControl =
    parameter.display_factor === 1
      ? value
      : tidy(value / parameter.display_factor);

  return parameter.display_scale === parameter.fit_scale
    ? inControl
    : tidy(scaled(inControl, parameter.fit_scale / parameter.display_scale));
};

export const tidy = (value: number): number => Number(value.toPrecision(12));

const ENERGY_DECIMALS = 3;
const SMALLEST_SHOWN_ENERGY = 10 ** -ENERGY_DECIMALS;
// A fit that ends on a bound at 0 leaves up to 1e-11 eV of rounding, not a finding.
const ROUNDING_ENERGY = 1e-9;

/**
 * Energies to 1 meV, finer than their step, as a narrow gap's S can change sign within 0.01 eV. One
 * below 1 meV keeps two digits, so that it does not pass for zero, unless it is a fit's rounding. The session keeps every digit.
 */
export const shownValue = (
  parameter: Schema<"ParameterResponse">,
  value: number,
): number => {
  if (parameter.display_factor === 1) {
    return shortened(value);
  }

  if (Math.abs(value) < ROUNDING_ENERGY) {
    return 0;
  }

  // Adding 0 turns -0 into 0, so that no "-0" shows.
  return (
    Number(
      Math.abs(value) < SMALLEST_SHOWN_ENERGY
        ? value.toPrecision(2)
        : value.toFixed(ENERGY_DECIMALS),
    ) + 0
  );
};

/** The session keeps every digit. */
export const shortened = (value: number): number =>
  Number(value.toPrecision(6));

export const typedDisplayValue = (
  parameter: Schema<"ParameterResponse">,
  text: string,
): number | null => {
  const value = parseNumber(text);
  const { minimum, maximum } = entryRange(parameter);

  // Bounds as the screen shows them, so that a bound typed as shown counts, as that bound.
  return value !== null &&
    value >= Math.min(minimum, shownValue(parameter, minimum)) &&
    value <= Math.max(maximum, shownValue(parameter, maximum))
    ? Math.min(maximum, Math.max(minimum, value))
    : null;
};

/**
 * By whole control units, as on the desktop, but never more than the description's step, so a mass
 * or ratio moves by 0.01 in every model; an energy in eV moves by its eV step.
 */
export const sliderStep = (parameter: Schema<"ParameterResponse">): number => {
  const { step } = parameter.display_range;

  return parameter.display_factor === 1
    ? Math.min(parameter.display_scale, step)
    : step;
};

/** One keyboard step from a displayed value. A step is an increment, not a grid. */
export const steppedDisplayValue = (
  parameter: Schema<"ParameterResponse">,
  value: number,
  steps: number,
): number => {
  const { step } = parameter.display_range;
  // Within what a value may be typed, so that a key never drops a fixed SPB mass typed past the slider.
  const { minimum, maximum } = entryRange(parameter);

  return Math.min(maximum, Math.max(minimum, tidy(value + steps * step)));
};
