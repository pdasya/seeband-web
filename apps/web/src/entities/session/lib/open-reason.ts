import { coreToDisplay, parameterSymbol } from "@entities/fit-model/@x/session";
import type { Schema } from "@shared/api";
import { formatNumber } from "@shared/lib/numbers";

import { SESSION_STRINGS } from "../config/strings";
import { carrierTypesTie } from "./engine-summary";

const { endNotes, valueUnits } = SESSION_STRINGS.fit;
const { openReasons } = endNotes;

type Mode = Schema<"FitModeResponse">;
type NestedGrid = Schema<"NestedGrid">;

const OFFSET = "band_offset_k";
const RATIO = "mass_ratio";

const shown = (mode: Mode, name: string, core: number): string => {
  const parameter = mode.parameters.find((each) => each.name === name);

  return formatNumber(
    Number(
      (parameter === undefined
        ? core
        : coreToDisplay(parameter, core)
      ).toPrecision(3),
    ),
  );
};

const unitOf = (mode: Mode, name: string): string => {
  const units: Record<string, string> = valueUnits;
  const unit = mode.parameters.find((each) => each.name === name)?.display_unit;
  const symbol = unit === undefined ? undefined : units[unit];

  return symbol === undefined ? "" : ` ${symbol}`;
};

const rangeText = (
  mode: Mode,
  name: string,
  [low, high]: readonly [number, number],
): string =>
  `${shown(mode, name, low)} … ${shown(mode, name, high)}${unitOf(mode, name)}`;

const layoutText = (
  mode: Mode,
  layout: Readonly<Record<string, number>>,
): string =>
  [OFFSET, RATIO]
    .flatMap((name) => {
      const value = layout[name];

      return value === undefined
        ? []
        : [
            `${parameterSymbol(name)} ${shown(mode, name, value)}${unitOf(mode, name)}`,
          ];
    })
    .join(", ");

const profileReason = (
  mode: Mode,
  grid: NestedGrid,
  { reason, parameter, checked }: Schema<"NestedOpenReason">,
): string | null => {
  if (parameter === null || parameter === undefined) {
    return null;
  }
  const symbol = parameterSymbol(parameter);
  const searched = grid.searched[parameter];

  if (reason === "range_to_search_edge" && searched !== undefined) {
    return openReasons.toSearchEdge(
      symbol,
      rangeText(mode, parameter, searched),
    );
  }

  if (reason === "range_past_steps" && checked) {
    return openReasons.pastSteps(symbol, rangeText(mode, parameter, checked));
  }

  return reason === "profile_fit_failed"
    ? openReasons.profileFailed(symbol)
    : null;
};

const reasonText = (mode: Mode, grid: NestedGrid): string | null => {
  const open = grid.open_reason;

  if (open === null || open === undefined) {
    return null;
  }
  // Only what the fit was free to place: a held Δ or m₂/m₁ is not open.
  const free = [OFFSET, RATIO]
    .filter((name) => name in grid.searched)
    .map(parameterSymbol);

  switch (open.reason) {
    case "band_2_not_needed":
      return openReasons.notNeeded(free);
    case "range_not_checked":
      return openReasons.notChecked(free);
    case "lower_fit_found":
      return openReasons.lowerFit(layoutText(mode, open.layout ?? {}));
    case "equal_fit_elsewhere":
      return openReasons.equalFit(layoutText(mode, open.layout ?? {}));
    default:
      return profileReason(mode, grid, open);
  }
};

/** Why a fit is not determined, where the core says; else what the status means in general. */
export const notDeterminedNote = (
  result: Schema<"FitResponse">,
  mode: Mode | null,
): string => {
  if (carrierTypesTie(result)) {
    return endNotes.typesTie;
  }
  const grid = result.diagnostics?.engine?.nested;

  return (
    (mode && grid ? reasonText(mode, grid) : null) ?? endNotes.notDetermined
  );
};
