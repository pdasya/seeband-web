import type { CurveColor } from "@shared/ui/transport-chart";

/** Shared by the E(k) chart and the Model cards, so the two cannot drift apart. */
const BAND_COLORS: readonly CurveColor[] = ["blue", "orange", "teal"];
export const FERMI_COLOR: CurveColor = "purple";

export function bandColor(index: number): CurveColor {
  return BAND_COLORS[index % BAND_COLORS.length] ?? "blue";
}

export function colorVar(color: CurveColor): string {
  return `var(--accent-${color})`;
}

export function bandOfCurve(name: string): number | null {
  const match = /^band_(\d+)_energy_k$/.exec(name);

  return match?.[1] === undefined ? null : Number(match[1]) - 1;
}
