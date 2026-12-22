/**
 * Grain boundaries are a switch on a bulk law: acPhGB, disGB and acPhDisGB are acPh, dis and
 * acPhDis plus the boundary term.
 */

const SUFFIX = "GB";

const grainLaw = (base: string): string => `${base}${SUFFIX}`;

export const bulkLaw = (
  scattering: string,
  offered: readonly string[],
): string => {
  if (scattering.endsWith(SUFFIX)) {
    const base = scattering.slice(0, -SUFFIX.length);

    if (offered.includes(base)) {
      return base;
    }
  }

  return scattering;
};

export const hasGrainBoundaries = (
  scattering: string | null,
  offered: readonly string[],
): boolean =>
  scattering !== null && bulkLaw(scattering, offered) !== scattering;

/** Alloy disorder, with or without grain boundaries: its scale is F, band 2's weight G. */
export const isDisorder = (scattering: string | null): boolean =>
  scattering === "dis" || scattering === grainLaw("dis");

export const bulkLaws = (offered: readonly string[]): string[] =>
  offered.filter((id) => bulkLaw(id, offered) === id);

export const grainBoundariesOffered = (
  base: string,
  offered: readonly string[],
): boolean => offered.includes(grainLaw(base));

/** A bulk law without a grain-boundary variant, such as ionized impurities, turns them off. */
export const withGrainBoundaries = (
  base: string,
  on: boolean,
  offered: readonly string[],
): string =>
  on && grainBoundariesOffered(base, offered) ? grainLaw(base) : base;
