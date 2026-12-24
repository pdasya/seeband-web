import type { BandShape, BandType } from "../model/composition";
import { isDisorder } from "../model/grain-boundary";

/**
 * Energies count from band 1's edge on the electron energy axis, masses and transport weights
 * relative to band 1's. When band 1 goes, or explicit DPB needs its VB first, another band becomes
 * the reference, so every band keeps its absolute edge, mass and weight. The conductivity scale (A,
 * or F for alloy disorder) is band 1's channel, A·(N/N₁)·b·m₁/m per band, so it moves to the new
 * reference, as in the core's three-band relabelling.
 */

export interface Band {
  type: BandType;
  shape: BandShape;
  valleys: number;
}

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
  /**
   * The level that fills the bands, from band 1's edge, in K: μ at 300 K in DPB and E_F at 0 K
   * elsewhere. One stands in for the other across an edit, as a start only: a fit moves it.
   */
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
  model: string;
  bands: Band[];
  /** In the new model's names; a value left out keeps what that model had. */
  values: Record<string, number>;
  /** The former number (1-based) of the band that is now band 1, when it is not the old band 1. */
  newReference: number | null;
  fresh: string[];
}

const bandNames = (
  model: string,
  index: number,
  scattering: string | null,
): string[] => {
  if (model === "dpb") {
    return ["mass_ratio", "band_offset_k", dpbWeight(scattering), "D"];
  }

  if (model === "tpb" || model === "kpb") {
    const prefix = `b${String(index + 1)}.`;

    return ["edge_offset_k", "mass_ratio", "weight", "crossover_ratio"].map(
      (name) => prefix + name,
    );
  }

  return [];
};

export const MAX_BANDS = 3;

const finite = (value: number | undefined): number | undefined =>
  value !== undefined && Number.isFinite(value) ? value : undefined;

/** The conductivity scale is F for alloy disorder and A otherwise, in every model. */
const amplitudeName = (scattering: string | null) =>
  isDisorder(scattering) ? "F" : "A";

/** The weight of band 2 in explicit DPB is G for alloy disorder and B otherwise. */
const dpbWeight = (scattering: string | null) =>
  isDisorder(scattering) ? "G" : "B";

const read = (
  model: string,
  bands: readonly Band[],
  values: Readonly<Record<string, number>>,
  scattering: string | null,
): Reading => ({
  ...readBands(model, bands, values, scattering),
  amplitude: finite(values[amplitudeName(scattering)]),
  firstValleys: bands[0]?.valleys,
});

const readBands = (
  model: string,
  bands: readonly Band[],
  values: Readonly<Record<string, number>>,
  scattering: string | null,
): Reading => {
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
      // Sessions saved before μ at 300 K hold E_F.
      fermiK: get("mu_300_k") ?? get("fermi_energy"),
      massMe: get("m1"),
    };
  }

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
};

/** The model a set of bands makes: one Kane band at most, and three bands parabolic only. */
export const modelOfBands = (bands: readonly Band[]): string => {
  const kane = bands.some(({ shape }) => shape === "kane");

  if (bands.length >= 3) {
    return "tpb";
  }

  if (bands.length === 2) {
    return kane ? "kpb" : "dpb";
  }

  return kane ? "skb" : "spb";
};

const minus = (a: number | undefined, b: number | undefined) =>
  a === undefined || b === undefined ? undefined : a - b;
const over = (a: number | undefined, b: number | undefined) =>
  a === undefined || b === undefined || b === 0 ? undefined : a / b;
const times = (a: number | undefined, b: number | undefined) =>
  a === undefined || b === undefined ? undefined : a * b;

/** The reading with its band `reference` as band 1: every value relative to that band instead. */
const rebased = (reading: Reading, reference: number): Reading => {
  const base = reading.bands[reference];

  if (base === undefined) {
    return reading;
  }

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
};

/** One band has carriers at 0 K only with E_F inside it, where μ at 300 K may lie outside. */
const START_INSIDE_BAND_K = 100;

const insideOneBand = (
  type: BandType | undefined,
  fermiK: number | undefined,
): number | undefined => {
  const sign = type === "vb" ? -1 : 1;

  return fermiK === undefined || sign * fermiK > 0
    ? fermiK
    : sign * START_INSIDE_BAND_K;
};

type Setter = (name: string, value: number | undefined) => void;

const writeOneBand = (model: string, reading: Reading, set: Setter): void => {
  const [first] = reading.bands;
  // The sign of the one band's mass is its type. Its N valleys go into its density-of-states
  // mass, N^(2/3) times one valley's as one band has no valley count.
  const valleys = first?.valleys ?? 1;
  const sign = first?.type === "vb" ? -1 : 1;
  set(
    "band_mass",
    reading.massMe === undefined
      ? undefined
      : sign * valleys ** (2 / 3) * reading.massMe,
  );
  set("C", first?.crossover);

  if (model === "skb") {
    set("kane_gap_ev", reading.kaneGapEv);
  }
};

const writeDpb = (
  reading: Reading,
  scattering: string | null,
  set: Setter,
): void => {
  const [first, second] = reading.bands;
  set("m1", reading.massMe);
  set("mass_ratio", second?.massRatio);
  set("band_offset_k", second?.edgeK);
  set(dpbWeight(scattering), second?.weight);
  set("C", first?.crossover);
  set("D", second?.crossover);
};

const writeManyBands = (model: string, reading: Reading, set: Setter): void => {
  set("b1.mass_me", reading.massMe);
  reading.bands.forEach((band, at) => {
    const prefix = `b${String(at + 1)}.`;
    set(`${prefix}crossover_ratio`, band.crossover);

    if (at === 0) {
      return;
    }
    set(`${prefix}edge_offset_k`, band.edgeK);
    set(`${prefix}mass_ratio`, band.massRatio);
    set(`${prefix}weight`, band.weight);
  });

  if (model === "kpb") {
    set("kane_gap_ev", reading.kaneGapEv);
  }
};

const write = (
  model: string,
  reading: Reading,
  scattering: string | null,
): Record<string, number> => {
  const values: Record<string, number> = {};
  const set: Setter = (name, value) => {
    if (value !== undefined && Number.isFinite(value)) {
      values[name] = value;
    }
  };
  set(amplitudeName(scattering), reading.amplitude);

  if (model === "spb" || model === "skb") {
    set("fermi_energy", insideOneBand(reading.bands[0]?.type, reading.fermiK));
    writeOneBand(model, reading, set);
  } else if (model === "dpb") {
    set("mu_300_k", reading.fermiK);
    writeDpb(reading, scattering, set);
  } else {
    set("fermi_energy", reading.fermiK);
    writeManyBands(model, reading, set);
  }

  return values;
};

/** Explicit DPB orders a valence band before a conduction band: the order the bands take there. */
const ordered =
  (model: string, count: number): ((bands: BandValues[]) => number[]) =>
  (bands) => {
    const order = Array.from({ length: count }, (_, at) => at);

    if (model !== "dpb") {
      return order;
    }
    const [first, second] = bands;

    return first?.type === "cb" && second?.type === "vb" ? [1, 0] : order;
  };

const finish = (
  reading: Reading,
  formerNumbers: readonly number[],
  scattering: string | null,
): BandEdit => {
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
};

export const removeBand = ({
  model,
  bands,
  values,
  scattering,
  index,
}: {
  model: string;
  bands: readonly Band[];
  values: Readonly<Record<string, number>>;
  scattering: string | null;
  index: number;
}): BandEdit | null => {
  if (bands.length <= 1 || index < 0 || index >= bands.length) {
    return null;
  }
  const reading = read(model, bands, values, scattering);
  const kept = reading.bands.filter((_, at) => at !== index);
  const formerNumbers = bands
    .map((_, at) => at + 1)
    .filter((number) => number !== index + 1);

  // Without the Kane band there is no Kane gap to keep.
  return finish({ ...reading, bands: kept }, formerNumbers, scattering);
};

export const addBand = (
  model: string,
  bands: readonly Band[],
  values: Readonly<Record<string, number>>,
  scattering: string | null,
): BandEdit | null => {
  if (bands.length >= MAX_BANDS || bands.length === 0) {
    return null;
  }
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

  return {
    ...edit,
    fresh: bandNames(edit.model, edit.bands.length - 1, scattering),
  };
};
