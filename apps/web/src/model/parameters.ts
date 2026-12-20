import type { components } from "@seeband/api-client";

import { parseNumber } from "@lib/numbers";
import type { FitModeDescription } from "@model/selection";
import type { Selection } from "@session/store";
import { STRINGS } from "@strings";

export type ParameterDescription = components["schemas"]["ParameterResponse"];
export type FitBounds = components["schemas"]["BoundsInput"];

export function parameterSymbol(name: string): string {
  const known: Record<string, string> = STRINGS.parameters.symbols;

  return known[name] ?? name;
}

/** The band that the sign of the SPB mass selects, from its core value, or none at 0. */
export function bandType(
  parameter: ParameterDescription,
  value: number,
): { short: string; name: string; conduction: boolean } | null {
  if (
    parameter.name !== "band_mass" ||
    !Number.isFinite(value) ||
    value === 0
  ) {
    return null;
  }

  return value > 0
    ? {
        short: STRINGS.parameters.bandType.conduction,
        name: STRINGS.parameters.bandType.conductionName,
        conduction: true,
      }
    : {
        short: STRINGS.parameters.bandType.valence,
        name: STRINGS.parameters.bandType.valenceName,
        conduction: false,
      };
}

/** A mode with no choice of scattering uses all its parameters, whatever they list. */
export function visibleParameters(
  mode: FitModeDescription,
  scattering: string | null,
): ParameterDescription[] {
  const chosen = scattering ?? mode.default_scattering;

  return parametersForScattering(mode, chosen).filter(
    (parameter) =>
      mode.scattering.length === 0 ||
      parameter.scattering.length === 0 ||
      (chosen != null && parameter.scattering.includes(chosen)),
  );
}

export function parametersForScattering(
  mode: FitModeDescription,
  scattering: string | null | undefined,
): ParameterDescription[] {
  const overrides = mode.parameter_overrides?.[scattering ?? ""] ?? [];

  return [
    ...new Map(
      [...mode.parameters, ...overrides].map((p) => [p.name, p]),
    ).values(),
  ];
}

export function editableParameters(
  mode: FitModeDescription,
  scattering: string | null,
): { parameter: ParameterDescription; bounds: FitBounds }[] {
  return visibleParameters(mode, scattering).flatMap((parameter) => {
    const { fit_bounds: bounds, role, bounds_editable: editable } = parameter;

    return role === "fitted" && editable && bounds != null
      ? [{ parameter, bounds }]
      : [];
  });
}

/**
 * In core units. Numerical allowances for a first look, not bounds for a sample; a signed mass
 * takes them on its start's branch, as a fit keeps that branch.
 */
export function explorationBounds(
  parameter: ParameterDescription,
  start: number,
): FitBounds | null {
  const preset = parameter.exploration_bounds;

  if (preset == null) {
    return null;
  }

  return parameter.exploration_by_branch === true && start < 0
    ? { lower: -preset.upper, upper: -preset.lower }
    : { lower: preset.lower, upper: preset.upper };
}

/**
 * The range a typed value may take, in display units: the control's, or for a fixed parameter with
 * a preset, such as the SPB mass, the preset's, of either sign where it bounds a magnitude.
 */
export function entryRange(parameter: ParameterDescription): {
  minimum: number;
  maximum: number;
} {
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
}

export function withCustomRange(
  parameter: ParameterDescription,
  bounds: FitBounds | undefined,
): ParameterDescription {
  return bounds === undefined
    ? parameter
    : {
        ...parameter,
        display_range: {
          ...parameter.display_range,
          minimum: coreToDisplay(parameter, bounds.lower),
          maximum: coreToDisplay(parameter, bounds.upper),
        },
      };
}

export type ParameterSelection = Pick<
  Selection,
  "parameterization" | "bandConfiguration"
> &
  Partial<Pick<Selection, "scattering">>;

/** Every parameter in core units. Virgin E_F starts follow the selected bands; stored values win. */
export function parameterValues(
  mode: FitModeDescription,
  saved: Readonly<Record<string, number>> | undefined,
  selection?: ParameterSelection,
): Record<string, number> {
  const values = Object.fromEntries(
    parametersForScattering(
      mode,
      selection?.scattering ?? mode.default_scattering,
    ).map((parameter) => [
      parameter.name,
      saved?.[parameter.name] ?? parameter.core_range.default,
    ]),
  );

  if (
    selection?.parameterization === "explicit_fermi_v1" &&
    saved?.fermi_energy === undefined
  ) {
    const energy = mode.parameters.find(({ name }) => name === "fermi_energy");
    const offset =
      mode.band_2_edge == null ? undefined : values[mode.band_2_edge];

    if (energy !== undefined && offset !== undefined) {
      // Initial suggestions only: the server validates carrier populations and all fitted states.
      const scale =
        Math.abs(energy.core_range.default) || energy.core_range.step;
      const low = Math.min(0, offset);
      const high = Math.max(0, offset);
      values.fermi_energy =
        selection.bandConfiguration === "cb_cb"
          ? low + scale
          : selection.bandConfiguration === "vb_vb"
            ? high - scale
            : low - scale;
    }
  }

  return values;
}

// As the core converts: dividing where a scale is a fraction, which keeps the last bit.
function scaled(value: number, scale: number): number {
  return scale > 0 && scale < 1 ? value / Math.round(1 / scale) : value * scale;
}

export function coreToDisplay(
  parameter: ParameterDescription,
  value: number,
): number {
  const inControl =
    parameter.display_scale === parameter.fit_scale
      ? value
      : scaled(value, parameter.display_scale / parameter.fit_scale);

  return parameter.display_factor === 1
    ? inControl
    : inControl * parameter.display_factor;
}

/** Tidied, so 2.55 at display scale 0.01 gives 255 as the desktop sends, not 254.99999999999997. */
export function displayToCore(
  parameter: ParameterDescription,
  value: number,
): number {
  // Tidied as below, so that an energy shown in eV comes back to the same whole kelvin.
  const inControl =
    parameter.display_factor === 1
      ? value
      : tidy(value / parameter.display_factor);

  return parameter.display_scale === parameter.fit_scale
    ? inControl
    : tidy(scaled(inControl, parameter.fit_scale / parameter.display_scale));
}

export function tidy(value: number): number {
  return Number(value.toPrecision(12));
}

/** Energies to their 0.01 eV step, as finer digits cannot be set; the session keeps every digit. */
export function shownValue(
  parameter: ParameterDescription,
  value: number,
): number {
  if (parameter.display_factor === 1) {
    return shortened(value);
  }
  const decimals = Math.max(
    0,
    -Math.floor(Math.log10(parameter.display_range.step)),
  );

  // Adding 0 turns -0 into 0, so that no "-0" shows.
  return Number(value.toFixed(decimals)) + 0;
}

/** Such as 0,12 for a fitted 1234.567 K, so that leaving a field as it is changes nothing. */
export function isShownValue(
  parameter: ParameterDescription,
  displayed: number,
  typed: number,
): boolean {
  return typed === displayed || typed === shownValue(parameter, displayed);
}

/** The session keeps every digit. */
export function shortened(value: number): number {
  return Number(value.toPrecision(6));
}

export function typedDisplayValue(
  parameter: ParameterDescription,
  text: string,
): number | null {
  const value = parseNumber(text);
  const { minimum, maximum } = entryRange(parameter);

  // Bounds as the screen shows them, so that a bound typed as shown counts, as that bound.
  return value !== null &&
    value >= Math.min(minimum, shownValue(parameter, minimum)) &&
    value <= Math.max(maximum, shownValue(parameter, maximum))
    ? Math.min(maximum, Math.max(minimum, value))
    : null;
}

/**
 * By whole control units, as on the desktop, but never more than the description's step, so a mass
 * or ratio moves by 0.01 in every model; an energy in eV moves by its eV step.
 */
export function sliderStep(parameter: ParameterDescription): number {
  const { step } = parameter.display_range;

  return parameter.display_factor === 1
    ? Math.min(parameter.display_scale, step)
    : step;
}

/** One keyboard step from a displayed value. A step is an increment, not a grid. */
export function steppedDisplayValue(
  parameter: ParameterDescription,
  value: number,
  steps: number,
): number {
  const { step } = parameter.display_range;
  // Within what a value may be typed, so that a key never drops a fixed SPB mass typed past the slider.
  const { minimum, maximum } = entryRange(parameter);

  return Math.min(maximum, Math.max(minimum, tidy(value + steps * step)));
}
