import { bulkLaw, hasGrainBoundaries } from "@/model/grainBoundary";
import type { ParameterDescription } from "@/model/parameters";
import { STRINGS } from "@/strings";

const { parameters: text } = STRINGS;

// The parameters whose size sets σ, whose hint marks the bulk part under grain boundaries.
const CONDUCTIVITY_SCALES = new Set(["A", "F"]);

/**
 * The short hover text of a parameter: name, other names and unit. The most specific text wins,
 * by model, then by the bulk scattering law, then by name; a parameter with none shows its
 * meaning and unit, so a new one needs no change here.
 */
export function parameterHint(
  parameter: ParameterDescription,
  model: string | undefined,
  /** The chosen law, or the mode's default where none is chosen. */
  law: string | null,
  /** The laws the mode offers. */
  offered: readonly string[],
): string {
  const { name } = parameter;
  const bulk = law === null ? null : bulkLaw(law, offered);
  const short =
    (model === undefined ? undefined : text.hints.byModel[model]?.[name]) ??
    (bulk === null ? undefined : text.hints.byLaw[name]?.[bulk]) ??
    text.hints.byName[name];
  if (short === undefined) {
    return meaningHint(parameter);
  }
  return CONDUCTIVITY_SCALES.has(name) && hasGrainBoundaries(law, offered)
    ? `${short}${text.hints.bulk}`
    : short;
}

function meaningHint({
  meaning,
  display_unit: unit,
}: ParameterDescription): string {
  const known: Record<string, string> = text.units;
  const shown = known[unit] ?? unit;
  return shown === "" ? meaning : `${meaning}, ${shown}`;
}
