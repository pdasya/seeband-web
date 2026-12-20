import {
  visibleParameters,
  type FitBounds,
  type ParameterDescription,
} from "@/model/parameters";
import type { FitModeDescription } from "@/model/selection";
import type { SessionState } from "@/session/store";

export interface AssumedBound {
  parameter: ParameterDescription;
  /** In core units: the user's own, else the description's. */
  bounds: FitBounds;
  custom: boolean;
}

/**
 * What the user must accept first. The defaults are starting assumptions, not values for a sample;
 * start values are not included, as a fit moves them.
 */
export interface FitAssumptions {
  bounds: AssumedBound[];
  degeneracy: { band1: number; band2: number } | null;
}

export function fitAssumptions(
  state: Pick<SessionState, "selection" | "customBounds">,
  mode: FitModeDescription,
): FitAssumptions {
  const { selection } = state;
  const custom = state.customBounds[mode.id] ?? {};
  return {
    bounds: visibleParameters(mode, selection.scattering).flatMap(
      (parameter) => {
        const defaults = parameter.fit_bounds;
        if (parameter.role !== "fitted" || defaults == null) {
          return [];
        }
        const chosen = parameter.bounds_editable
          ? custom[parameter.name]
          : undefined;
        return [
          {
            parameter,
            bounds: chosen ?? { lower: defaults.lower, upper: defaults.upper },
            custom: chosen !== undefined,
          },
        ];
      },
    ),
    degeneracy:
      mode.degeneracy == null
        ? null
        : {
            band1: selection.band1Degeneracy,
            band2: selection.band2Degeneracy,
          },
  };
}

/**
 * An acceptance holds only while this stays; held parameters count, as releasing one fits it within
 * the accepted bounds.
 */
export function assumptionsKey(
  mode: FitModeDescription,
  scattering: string | null,
  assumptions: FitAssumptions,
): string {
  return JSON.stringify({
    mode: mode.id,
    scattering,
    // Every parameter, so that a description of other parameters, as explicit bands, differs.
    parameters: mode.parameters.map(({ name }) => name).sort(),
    bounds: assumptions.bounds
      .map(({ parameter, bounds }) => [
        parameter.name,
        bounds.lower,
        bounds.upper,
      ])
      .sort(([a], [b]) => String(a).localeCompare(String(b))),
    degeneracy: assumptions.degeneracy,
  });
}
