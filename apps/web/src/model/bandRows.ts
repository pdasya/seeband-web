import type { BandShape, BandType } from "@/model/composition";
import type { Selection } from "@/session/store";

export type { BandShape };

export type DpbConfiguration = NonNullable<Selection["bandConfiguration"]>;

/**
 * The model each number of bands selects, with a Kane band among them or not. Model ids stay as
 * they were: one band is SPB or SKB, two DPB or Kane + parabolic, three TPB (parabolic only).
 */
export function modelForBands(count: number, shape: BandShape): string {
  if (count >= 3) return "tpb";
  if (count === 2) return shape === "kane" ? "kpb" : "dpb";
  return shape === "kane" ? "skb" : "spb";
}

export function bandCount(model: string | null): number {
  if (model === "tpb") return 3;
  if (model === "dpb" || model === "kpb") return 2;
  return 1;
}

export function shapeOf(model: string | null): BandShape {
  return model === "skb" ? "kane" : "parabolic";
}

/** The types of explicit DPB's two bands. */
export function configurationTypes(
  configuration: DpbConfiguration,
): [BandType, BandType] {
  if (configuration === "vb_vb") return ["vb", "vb"];
  if (configuration === "cb_cb") return ["cb", "cb"];
  return ["vb", "cb"];
}

/** Explicit DPB orders VB before CB, so a CB band 1 with a VB band 2 has no configuration. */
export function configurationOf(
  band1: BandType,
  band2: BandType,
): DpbConfiguration | null {
  if (band1 === "vb") return band2 === "vb" ? "vb_vb" : "vb_cb";
  return band2 === "cb" ? "cb_cb" : null;
}

/** A single band's type is the sign of its mass: CB above 0, VB below. */
export function singleBandType(mass: number | undefined): BandType | null {
  if (mass === undefined || !Number.isFinite(mass) || mass === 0) return null;
  return mass > 0 ? "cb" : "vb";
}

/**
 * The parameters that change sign with a single band's type: its mass, and the Fermi energy, which
 * both SPB and SKB need on the mass's side (sign(m)·E_F > 0) for a chemical potential to exist.
 */
export function flippedForType(
  values: Readonly<Record<string, number>>,
  type: BandType,
): Record<string, number> {
  const mass = values.band_mass;
  if (mass === undefined || singleBandType(mass) === type) return {};
  const sign = type === "cb" ? 1 : -1;
  const flipped: Record<string, number> = {
    band_mass: sign * Math.abs(mass),
  };
  const fermi = values.fermi_energy;
  if (fermi !== undefined && fermi !== 0)
    flipped.fermi_energy = sign * Math.abs(fermi);
  return flipped;
}

/** Bounds mirrored through 0, so that a flipped start stays inside its own bounds. */
export function mirroredBounds<T extends { lower: number; upper: number }>(
  bounds: T,
): T {
  return { ...bounds, lower: -bounds.upper, upper: -bounds.lower };
}
