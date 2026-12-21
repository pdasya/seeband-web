import type { Schema } from "@shared/api";

import { FIT_MODEL_STRINGS } from "../config/strings";
import { bulkLaw, hasGrainBoundaries } from "../model/grain-boundary";

const { parameters: text } = FIT_MODEL_STRINGS;

// The parameters whose size sets σ, whose hint marks the bulk part under grain boundaries.
const CONDUCTIVITY_SCALES = new Set(["A", "F"]);

const shortHint = (
  name: string,
  model: string | undefined,
  bulk: string | null,
): string | undefined =>
  (model === undefined ? undefined : text.hints.byModel[model]?.[name]) ??
  (bulk === null ? undefined : text.hints.byLaw[name]?.[bulk]) ??
  text.hints.byName[name];

/**
 * Most specific first: model, bulk law, then name; else meaning and unit, so a new one needs no
 * change.
 */
export const parameterHint = (
  parameter: Schema<"ParameterResponse">,
  model: string | undefined,
  law: string | null,
  offered: readonly string[],
): string => {
  const { name } = parameter;
  const short = shortHint(
    name,
    model,
    law === null ? null : bulkLaw(law, offered),
  );

  if (short === undefined) {
    return meaningHint(parameter);
  }

  return CONDUCTIVITY_SCALES.has(name) && hasGrainBoundaries(law, offered)
    ? `${short}${text.hints.bulk}`
    : short;
};

const meaningHint = ({
  meaning,
  display_unit: unit,
}: Schema<"ParameterResponse">): string => {
  const known: Record<string, string> = text.units;
  const shown = known[unit] ?? unit;

  return shown === "" ? meaning : `${meaning}, ${shown}`;
};
