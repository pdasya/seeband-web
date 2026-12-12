import type { components } from "@seeband/api-client";

import { parseNumber } from "@/lib/numbers";
import type { FitModeDescription } from "@/model/selection";
import type { Selection } from "@/session/store";
import { STRINGS } from "@/strings";

export type ParameterDescription = components["schemas"]["ParameterResponse"];
export type FitBounds = components["schemas"]["BoundsInput"];

/** How a parameter is written. Any other shows its name, so a new one needs no change. */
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

/** Server-described overrides replace existing names and may add structural inputs. */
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

/** What a fit of this mode lets the user bound, with the bounds of its description. */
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
 * The wide exploration preset of a parameter (#261), in core units, or null where it has none. A
 * signed mass takes it on the branch of its start's sign, as a fit keeps that branch. These are
 * numerical allowances for a first look, not bounds for a sample.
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
  // E_F and the band offsets slide over ±3 eV, and are typed as far as a fit may take them.
  const bounds = parameter.fit_bounds;
  if (hasEnergyBound(parameter.name) && bounds != null) {
    return {
      minimum: Math.min(minimum, coreToDisplay(parameter, bounds.lower)),
      maximum: Math.max(maximum, coreToDisplay(parameter, bounds.upper)),
    };
  }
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

/**
 * The control of a parameter over the bounds a fit uses: the user's, as on the desktop they set its
 * range, or else the description's fit bounds.
 */
/** The slider span in eV of E_F and the band offsets, inside any wider description's. */
export const ENERGY_BOUND_EV = 3;

/** E_F and the band offsets E_i − E_1, whose sliders span ±3 eV. */
function hasEnergyBound(name: string): boolean {
  return (
    name === "fermi_energy" ||
    name === "band_offset_k" ||
    /^b\d+\.edge_offset_k$/.test(name)
  );
}

/**
 * E_F or a band offset with its slider spanning ±3 eV where the description's range is wider. Only
 * the slider: a fit keeps the description's bounds, as D34 widened E_F to ±38000 K (3,27 eV) so it
 * can reach into a band 2 near 3 eV. Narrower ranges, as one band's ±0,26 eV, stay, and bounds a
 * user sets replace the span as any others.
 */
export function withEnergyBounds(
  parameter: ParameterDescription,
): ParameterDescription {
  const bounds = parameter.fit_bounds;
  if (
    !hasEnergyBound(parameter.name) ||
    parameter.display_unit !== "eV" ||
    parameter.bounds_editable !== true ||
    bounds == null
  )
    return parameter;
  const { minimum, maximum } = parameter.display_range;
  return {
    ...parameter,
    display_range: {
      ...parameter.display_range,
      minimum: Math.max(minimum, -ENERGY_BOUND_EV),
      maximum: Math.min(maximum, ENERGY_BOUND_EV),
    },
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
  // To the unit a user sees, such as eV for an energy in K.
  return parameter.display_factor === 1
    ? inControl
    : inControl * parameter.display_factor;
}

/**
 * Tidied where the scales differ, so 2.55 at a display scale of 0.01 and a fit scale of 1 gives 255,
 * as the desktop's slider sends, where 2.55 * 100 is 254.99999999999997.
 */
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

/** A displayed number, without the noise of binary fractions such as 1.1500000000000001. */
export function tidy(value: number): number {
  return Number(value.toPrecision(12));
}

/**
 * A displayed value as the screen shows it: an energy in eV to its step, 0.01 eV, as more digits
 * say nothing a user can set, and any other value shortened. The session keeps every digit.
 */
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

/**
 * Whether a typed number is what a field shows for a value, such as 0,12 for a fitted 1234.567 K,
 * so that leaving a field as it is changes nothing, to the last bit.
 */
export function isShownValue(
  parameter: ParameterDescription,
  displayed: number,
  typed: number,
): boolean {
  return typed === displayed || typed === shownValue(parameter, displayed);
}

/** What a field shows, as a fit's value has more digits than fit. The session keeps them all. */
export function shortened(value: number): number {
  return Number(value.toPrecision(6));
}

/** The displayed number a typed text stands for, or null if it is not one within the range. */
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
 * How far the slider moves, in displayed units: by whole control units, as on the desktop, but
 * never by more than the description's step, so a mass or a ratio moves by 0.01 in every model.
 * A value shown in another unit, as an energy in eV, moves by the step of that unit.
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
