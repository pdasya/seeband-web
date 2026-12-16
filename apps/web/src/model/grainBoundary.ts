/**
 * Grain boundaries are a switch on top of a bulk scattering law, not an entry of their own: the
 * core's laws acPhGB, disGB and acPhDisGB are acPh, dis and acPhDis with the boundary term.
 */

const SUFFIX = "GB";

/** The core law with grain boundaries on `base`, such as acPhGB for acPh. */
export function grainLaw(base: string): string {
  return `${base}${SUFFIX}`;
}

/** The bulk law under a scattering id: acPh for acPhGB, and any other id as it is. */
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

/** The laws the scattering menu lists: the bulk laws, without their grain-boundary variants. */
export function bulkLaws(offered: readonly string[]): string[] {
  return offered.filter((id) => bulkLaw(id, offered) === id);
}

/** Whether the mode offers grain boundaries on this bulk law. */
export function grainBoundariesOffered(
  base: string,
  offered: readonly string[],
): boolean {
  return offered.includes(grainLaw(base));
}

/**
 * The scattering after a change of the bulk law or of the switch. A bulk law without a
 * grain-boundary variant, such as ionized impurities, turns them off.
 */
export function withGrainBoundaries(
  base: string,
  on: boolean,
  offered: readonly string[],
): string {
  return on && grainBoundariesOffered(base, offered) ? grainLaw(base) : base;
}
