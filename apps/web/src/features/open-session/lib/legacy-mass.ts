import type { HallMassConvention } from "@entities/session";

/**
 * The mass to convert with: the saved Hall mass when there is one, else the one typed in. An older
 * all-valley DOS mass includes the multiplicity at the time it was saved, independently of the
 * multiplicities confirmed for the new fit.
 */
export const migrationMass = ({
  hallMass,
  convention,
  savedN1,
  typed,
}: {
  hallMass: number | undefined;
  convention: HallMassConvention | "";
  savedN1: number;
  typed: number | null;
}): number | null => {
  if (hallMass === undefined) {
    return typed;
  }

  if (convention === "") {
    return null;
  }

  return convention === "all_valley"
    ? hallMass / Math.cbrt(savedN1) ** 2
    : hallMass;
};

const isMultiplicity = (value: number | null): value is number =>
  value !== null && value > 0 && Number.isInteger(value);

/** The conversion's inputs, once all of them are valid. */
export const migrationInputs = (
  mass: number | null,
  band1: number | null,
  band2: number | null,
): { mass: number; band1: number; band2: number } | null =>
  mass !== null &&
  Number.isFinite(mass) &&
  mass > 0 &&
  isMultiplicity(band1) &&
  isMultiplicity(band2)
    ? { mass, band1, band2 }
    : null;
