/**
 * Grain boundaries are a switch on a bulk law: acPhGB, disGB and acPhDisGB are acPh, dis and
 * acPhDis plus the boundary term.
 */

const SUFFIX = "GB";

export function grainLaw(base: string): string {
  return `${base}${SUFFIX}`;
}

export function bulkLaw(
  scattering: string,
  offered: readonly string[],
): string {
  if (scattering.endsWith(SUFFIX)) {
    const base = scattering.slice(0, -SUFFIX.length);
    if (offered.includes(base)) return base;
  }
  return scattering;
}

export function hasGrainBoundaries(
  scattering: string | null,
  offered: readonly string[],
): boolean {
  return scattering !== null && bulkLaw(scattering, offered) !== scattering;
}

/** Alloy disorder, with or without grain boundaries: its scale is F, band 2's weight G. */
export function isDisorder(scattering: string | null): boolean {
  return scattering === "dis" || scattering === grainLaw("dis");
}

export function bulkLaws(offered: readonly string[]): string[] {
  return offered.filter((id) => bulkLaw(id, offered) === id);
}

export function grainBoundariesOffered(
  base: string,
  offered: readonly string[],
): boolean {
  return offered.includes(grainLaw(base));
}

/** A bulk law without a grain-boundary variant, such as ionized impurities, turns them off. */
export function withGrainBoundaries(
  base: string,
  on: boolean,
  offered: readonly string[],
): string {
  return on && grainBoundariesOffered(base, offered) ? grainLaw(base) : base;
}
