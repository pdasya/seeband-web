import type { BandShape, BandType } from "@/model/composition";
import { isDisorder } from "@/model/grainBoundary";

/**
 * Removing or adding a band of the Model's cards, with each remaining band's values kept on that
 * band. Each model names a band's values its own way: one band has a signed `band_mass`, explicit
 * DPB has `m1`, `mass_ratio`, `band_offset_k` and B or G, and band compositions have `bᵢ.*`. So
 * the values are read into one description per band, the band removed or added, and written in
 * the names of the model the bands now make.
 *
 * Energies count from band 1's edge on the electron energy axis, masses and transport weights
 * relative to band 1's, in every model. When band 1 goes, or explicit DPB needs its valence band
 * first, another band becomes the reference: its edge, mass and weight become the zero and the
 * units, so that every band keeps its absolute edge, mass and weight. The conductivity scale (A,
 * or F for alloy disorder) is band 1's channel, A·(N/N₁)·b·m₁/m for each band, so it becomes the
 * new reference band's, as the core's own relabelling of three bands does.
 */

export interface Band {
  type: BandType;
  shape: BandShape;
  valleys: number;
}

/** One band's values, relative to the band 1 they were read with. */
interface BandValues extends Band {
  /** Edge minus band 1's edge, in K. */
  edgeK?: number | undefined;
  /** Single-valley mass over band 1's. */
  massRatio?: number | undefined;
  /** Transport weight over band 1's. */
  weight?: number | undefined;
  /** τ_ac/τ_dis at 300 K, for acoustic phonons with alloy disorder. */
  crossover?: number | undefined;
}

interface Reading {
  bands: BandValues[];
  /** E_F from band 1's edge, in K. */
  fermiK?: number | undefined;
  /** Band 1's single-valley mass magnitude, in mₑ. */
  massMe?: number | undefined;
  /** The Kane gap, in eV, of the Kane band. */
  kaneGapEv?: number | undefined;
  /** A, or F for alloy disorder: band 1's conductivity scale. */
  amplitude?: number | undefined;
  /** Band 1's valley count, which the scale counts other bands' valleys against. */
  firstValleys?: number | undefined;
}

export interface BandEdit {
  /** The model the bands make. */
  model: string;
  /** In their new order, which explicit DPB may change. */
  bands: Band[];
  /** In the new model's names; a value left out keeps what that model had. */
  values: Record<string, number>;
  /** The former number (1-based) of the band that is now band 1, when it is not the old band 1. */
  newReference: number | null;
  /** The parameters of an added band, which start from the new model's defaults. */
  fresh: string[];
}

/** The names of band `index`'s own values (0-based, not band 1) in `model`. */
function bandNames(
  model: string,
  index: number,
  scattering: string | null,
): string[] {
  if (model === "dpb")
    return ["mass_ratio", "band_offset_k", dpbWeight(scattering), "D"];
  if (model === "tpb" || model === "kpb") {
    const prefix = `b${String(index + 1)}.`;
    return ["edge_offset_k", "mass_ratio", "weight", "crossover_ratio"].map(
      (name) => prefix + name,
    );
  }
  return [];
}

export const MAX_BANDS = 3;

const finite = (value: number | undefined): number | undefined =>
  value !== undefined && Number.isFinite(value) ? value : undefined;

/** The conductivity scale is F for alloy disorder and A otherwise, in every model. */
const amplitudeName = (scattering: string | null) =>
  isDisorder(scattering) ? "F" : "A";

/** The weight of band 2 in explicit DPB is G for alloy disorder and B otherwise. */
const dpbWeight = (scattering: string | null) =>
  isDisorder(scattering) ? "G" : "B";

function read(
  model: string,
  bands: readonly Band[],
  values: Readonly<Record<string, number>>,
  scattering: string | null,
): Reading {
  return {
    ...readBands(model, bands, values, scattering),
    amplitude: finite(values[amplitudeName(scattering)]),
    firstValleys: bands[0]?.valleys,
  };
}

function readBands(
  model: string,
  bands: readonly Band[],
  values: Readonly<Record<string, number>>,
  scattering: string | null,
): Reading {
  const get = (name: string) => finite(values[name]);
  if (model === "spb" || model === "skb") {
    const band = bands[0];
    const mass = get("band_mass");
    return {
      bands:
        band === undefined
          ? []
          : [
              {
                ...band,
                edgeK: 0,
                massRatio: 1,
                weight: 1,
                crossover: get("C"),
              },
            ],
      fermiK: get("fermi_energy"),
      // One band has no valley count, so its mass is that of its one valley.
      massMe: mass === undefined ? undefined : Math.abs(mass),
      kaneGapEv: get("kane_gap_ev"),
    };
  }
  if (model === "dpb") {
    return {
      bands: bands.map((band, at) =>
        at === 0
          ? { ...band, edgeK: 0, massRatio: 1, weight: 1, crossover: get("C") }
          : {
              ...band,
              edgeK: get("band_offset_k"),
              massRatio: get("mass_ratio"),
              weight: get(dpbWeight(scattering)),
              crossover: get("D"),
            },
      ),
      fermiK: get("fermi_energy"),
      massMe: get("m1"),
    };
  }
  // Band compositions: three parabolic bands, and Kane + parabolic.
  return {
    bands: bands.map((band, at) => {
      const prefix = `b${String(at + 1)}.`;
      return at === 0
        ? {
            ...band,
            edgeK: 0,
            massRatio: 1,
            weight: 1,
            crossover: get(`${prefix}crossover_ratio`),
          }
        : {
            ...band,
            edgeK: get(`${prefix}edge_offset_k`),
            massRatio: get(`${prefix}mass_ratio`),
            weight: get(`${prefix}weight`),
            crossover: get(`${prefix}crossover_ratio`),
          };
    }),
    fermiK: get("fermi_energy"),
    massMe: get("b1.mass_me"),
    kaneGapEv: get("kane_gap_ev"),
  };
}

/** The model a set of bands makes: one Kane band at most, and three bands parabolic only. */
export function modelOfBands(bands: readonly Band[]): string {
  const kane = bands.some(({ shape }) => shape === "kane");
  if (bands.length >= 3) return "tpb";
  if (bands.length === 2) return kane ? "kpb" : "dpb";
  return kane ? "skb" : "spb";
}

const minus = (a: number | undefined, b: number | undefined) =>
  a === undefined || b === undefined ? undefined : a - b;
const over = (a: number | undefined, b: number | undefined) =>
  a === undefined || b === undefined || b === 0 ? undefined : a / b;
const times = (a: number | undefined, b: number | undefined) =>
  a === undefined || b === undefined ? undefined : a * b;

/** The reading with its band `reference` as band 1: every value relative to that band instead. */
function rebased(reading: Reading, reference: number): Reading {
  const base = reading.bands[reference];
  if (base === undefined) return reading;
  return {
    ...reading,
    bands: reading.bands.map((band) => ({
      ...band,
      edgeK: minus(band.edgeK, base.edgeK),
      massRatio: over(band.massRatio, base.massRatio),
      weight: over(band.weight, base.weight),
    })),
    fermiK: minus(reading.fermiK, base.edgeK),
    massMe: times(reading.massMe, base.massRatio),
    // The new band 1's channel, A·(N_ref/N₁)·b_ref/M_ref, so that each band's channel stays.
    amplitude: times(
      reading.amplitude,
      over(
        times(base.valleys, base.weight),
        times(reading.firstValleys, base.massRatio),
      ),
    ),
    firstValleys: base.valleys,
  };
}

function write(
  model: string,
  reading: Reading,
  scattering: string | null,
): Record<string, number> {
  const values: Record<string, number> = {};
  const set = (name: string, value: number | undefined) => {
    if (value !== undefined && Number.isFinite(value)) values[name] = value;
  };
  const [first, second] = reading.bands;
  set("fermi_energy", reading.fermiK);
  set(amplitudeName(scattering), reading.amplitude);
  if (model === "spb" || model === "skb") {
    // The sign of the one band's mass is its type. Its N valleys go into its density-of-states
    // mass, N^(2/3) times one valley's (TDD §15.5), as one band has no valley count.
    const valleys = first?.valleys ?? 1;
    const sign = first?.type === "vb" ? -1 : 1;
    set(
      "band_mass",
      reading.massMe === undefined
        ? undefined
        : sign * valleys ** (2 / 3) * reading.massMe,
    );
    set("C", first?.crossover);
    if (model === "skb") set("kane_gap_ev", reading.kaneGapEv);
    return values;
  }
  if (model === "dpb") {
    set("m1", reading.massMe);
    set("mass_ratio", second?.massRatio);
    set("band_offset_k", second?.edgeK);
    set(dpbWeight(scattering), second?.weight);
    set("C", first?.crossover);
    set("D", second?.crossover);
    return values;
  }
  set("b1.mass_me", reading.massMe);
  reading.bands.forEach((band, at) => {
    const prefix = `b${String(at + 1)}.`;
    set(`${prefix}crossover_ratio`, band.crossover);
    if (at === 0) return;
    set(`${prefix}edge_offset_k`, band.edgeK);
    set(`${prefix}mass_ratio`, band.massRatio);
    set(`${prefix}weight`, band.weight);
  });
  if (model === "kpb") set("kane_gap_ev", reading.kaneGapEv);
  return values;
}

/** Explicit DPB orders a valence band before a conduction band: the order the bands take there. */
function ordered(
  model: string,
  count: number,
): (bands: BandValues[]) => number[] {
  return (bands) => {
    const order = Array.from({ length: count }, (_, at) => at);
    if (model !== "dpb") return order;
    const [first, second] = bands;
    return first?.type === "cb" && second?.type === "vb" ? [1, 0] : order;
  };
}

function finish(
  reading: Reading,
  formerNumbers: readonly number[],
  scattering: string | null,
): BandEdit {
  const model = modelOfBands(reading.bands);
  const order = ordered(model, reading.bands.length)(reading.bands);
  const reference = order[0] ?? 0;
  const formerReference = formerNumbers[reference] ?? 1;
  // Values are relative to the former band 1, so another band 1 measures them anew.
  const moved = formerReference === 1 ? reading : rebased(reading, reference);
  const bands = order
    .map((at) => moved.bands[at])
    .filter((band) => band !== undefined);
  const newReading = { ...moved, bands };
  return {
    model,
    bands: bands.map(({ type, shape, valleys }) => ({ type, shape, valleys })),
    values: write(model, newReading, scattering),
    newReference: formerReference === 1 ? null : formerReference,
    fresh: [],
  };
}

/**
 * The bands without band `index` (0-based), renumbered, with each remaining band's values in the
 * names of the model they make. One band is always left.
 */
export function removeBand(
  model: string,
  bands: readonly Band[],
  values: Readonly<Record<string, number>>,
  scattering: string | null,
  index: number,
): BandEdit | null {
  if (bands.length <= 1 || index < 0 || index >= bands.length) return null;
  const reading = read(model, bands, values, scattering);
  const kept = reading.bands.filter((_, at) => at !== index);
  const formerNumbers = bands
    .map((_, at) => at + 1)
    .filter((number) => number !== index + 1);
  // Without the Kane band there is no Kane gap to keep.
  return finish({ ...reading, bands: kept }, formerNumbers, scattering);
}

/**
 * The bands with a parabolic band of one valley after the last, of the other type where the model
 * can take it in that place, and its values left to the new model. Null at the band limit.
 */
export function addBand(
  model: string,
  bands: readonly Band[],
  values: Readonly<Record<string, number>>,
  scattering: string | null,
): BandEdit | null {
  if (bands.length >= MAX_BANDS || bands.length === 0) return null;
  const reading = read(model, bands, values, scattering);
  const last = bands[bands.length - 1];
  const opposite: BandType = last?.type === "vb" ? "cb" : "vb";
  // Explicit DPB cannot put a valence band after a conduction band, and the new band has no edge
  // to measure from yet: it takes the type of the last instead.
  const next = [
    ...reading.bands,
    { type: opposite, shape: "parabolic" as const, valleys: 1 },
  ];
  const type =
    modelOfBands(next) === "dpb" && last?.type === "cb" ? "cb" : opposite;
  const edit = finish(
    {
      ...reading,
      // Three bands are parabolic only, so a Kane band becomes parabolic, and its gap stays behind.
      bands: [
        ...reading.bands.map((band) =>
          bands.length + 1 >= MAX_BANDS
            ? { ...band, shape: "parabolic" as const }
            : band,
        ),
        { type, shape: "parabolic", valleys: 1 },
      ],
    },
    bands.map((_, at) => at + 1),
    scattering,
  );
  // The new band is the last, as no reference changes on adding one.
  return {
    ...edit,
    fresh: bandNames(edit.model, edit.bands.length - 1, scattering),
  };
}
