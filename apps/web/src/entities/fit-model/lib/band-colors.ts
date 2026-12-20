import type { CurveColor } from "@shared/ui/transport-chart";

/** Shared by the E(k) chart and the Model cards, so the two cannot drift apart. */
const BAND_COLORS: readonly CurveColor[] = ["blue", "orange", "teal"];
export const FERMI_COLOR: CurveColor = "purple";

export const bandColor = (index: number): CurveColor =>
  BAND_COLORS[index % BAND_COLORS.length] ?? "blue";

export const colorVar = (color: CurveColor): string => `var(--accent-${color})`;

export const bandOfCurve = (name: string): number | null => {
  const match = /^band_(\d+)_energy_k$/.exec(name);

  return match?.[1] === undefined ? null : Number(match[1]) - 1;
};
