import {
  visibleParameters,
  type FitBounds,
  type ParameterDescription,
} from "@/model/parameters";
import type { FitModeDescription } from "@/model/selection";
import type { SessionState } from "@/session/store";

/** One bound a fit rests on, as the review before a fit shows it. */
export interface AssumedBound {
  parameter: ParameterDescription;
  /** In core units: the user's own, else the description's. */
  bounds: FitBounds;
  /** Whether the user set them, rather than taking the description's. */
  custom: boolean;
}

/**
 * What a fit of this mode assumes and the user must accept first (#260): the bounds of every
 * parameter it can find, and N1 and N2 where the mode has valley multiplicities. The defaults are
 * starting assumptions, not values for a sample. Start values are not among them, as a fit moves
 * those.
 */
export interface FitAssumptions {
  bounds: AssumedBound[];
  /** Null for a mode without valley multiplicities. */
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
 * Names the assumptions of a fit of one mode, so that an acceptance holds only while they stay as
 * they were. Held parameters are part of it, as releasing one fits it within the bounds accepted.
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
