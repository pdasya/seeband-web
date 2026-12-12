import type { CurveColor } from "@/charts/figure";

/**
 * Each band's colour, as its line in the E(k) chart and its dot on its Model card show it, so that
 * the two cannot drift apart. The Fermi energy takes its own colour.
 */
export const BAND_COLORS: readonly CurveColor[] = ["blue", "orange", "teal"];
export const FERMI_COLOR: CurveColor = "purple";

/** Band `index`'s colour (0-based). */
export function bandColor(index: number): CurveColor {
  return BAND_COLORS[index % BAND_COLORS.length] ?? "blue";
}

/** A colour as CSS, from the tokens the chart reads too. */
export function colorVar(color: CurveColor): string {
  return `var(--accent-${color})`;
}

/** The band (0-based) whose edge an E(k) curve draws, or null for another curve. */
export function bandOfCurve(name: string): number | null {
  const match = /^band_(\d+)_energy_k$/.exec(name);
  return match?.[1] === undefined ? null : Number(match[1]) - 1;
}
