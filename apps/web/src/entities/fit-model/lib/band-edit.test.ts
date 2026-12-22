import { describe, expect, test } from "vitest";

import { addBand, type Band, modelOfBands, removeBand } from "./band-edit";

const band = (
  type: Band["type"],
  valleys = 1,
  shape: Band["shape"] = "parabolic",
): Band => ({
  type,
  shape,
  valleys,
});

// VB₁ at 0, CB₂ 1000 K above it, VB₃ 1400 K below it.
const THREE = [band("vb", 2), band("cb", 1), band("vb", 4)];
const THREE_VALUES = {
  fermi_energy: 200,
  "b1.mass_me": 0.5,
  "b2.edge_offset_k": 1000,
  "b2.mass_ratio": 2,
  "b2.weight": 3,
  "b3.edge_offset_k": -1400,
  "b3.mass_ratio": 4,
  "b3.weight": 6,
  "b1.crossover_ratio": 1.1,
  "b2.crossover_ratio": 1.2,
  "b3.crossover_ratio": 1.3,
  A: 4e4,
};

describe("removeBand", () => {
  test("band 2 of three: band 3 becomes band 2 with its own values, and band 1 stays the reference", () => {
    const edit = removeBand({
      model: "tpb",
      bands: THREE,
      values: THREE_VALUES,
      scattering: "acPhDis",
      index: 1,
    });
    expect(edit).toEqual({
      model: "dpb",
      bands: [band("vb", 2), band("vb", 4)],
      values: {
        // DPB takes the level as its μ at 300 K, a start for the next fit.
        mu_300_k: 200,
        // Band 1 stays, and so does its channel's scale.
        A: 4e4,
        m1: 0.5,
        mass_ratio: 4,
        band_offset_k: -1400,
        B: 6,
        C: 1.1,
        D: 1.3,
      },
      newReference: null,
      fresh: [],
    });
  });

  test("band 3 of three keeps bands 1 and 2 as they are", () => {
    const edit = removeBand({
      model: "tpb",
      bands: THREE,
      values: THREE_VALUES,
      scattering: "dis",
      index: 2,
    });
    expect(edit?.values).toMatchObject({
      band_offset_k: 1000,
      mass_ratio: 2,
      G: 3,
    });
    expect(edit?.values).not.toHaveProperty("B");
  });

  test("alloy disorder with grain boundaries keeps the disorder weight G", () => {
    const edit = removeBand({
      model: "tpb",
      bands: THREE,
      values: THREE_VALUES,
      scattering: "disGB",
      index: 2,
    });
    expect(edit?.values).toMatchObject({ G: 3 });
    expect(edit?.values).not.toHaveProperty("B");
  });

  test("band 1 of three: band 2 is the reference, and every band keeps its absolute edge, mass and weight", () => {
    // The CB and VB left would be out of explicit DPB's order, so take a composition that stays.
    const bands = [band("vb", 2), band("vb", 1), band("cb", 3)];
    const edit = removeBand({
      model: "tpb",
      bands,
      values: THREE_VALUES,
      scattering: "acPh",
      index: 0,
    });
    expect(edit?.newReference).toBe(2);
    expect(edit?.bands).toEqual([band("vb", 1), band("cb", 3)]);
    expect(edit?.values).toEqual({
      // E_F and band 3's edge from band 2's edge, 1000 K above band 1's.
      mu_300_k: 200 - 1000,
      band_offset_k: -1400 - 1000,
      // Band 2's own mass, 2 × 0,5, and band 3's over it.
      m1: 1,
      mass_ratio: 2,
      B: 2,
      // Band 2's channel, A·(N₂/N₁)·b₂/M₂ = 4e4 · (1/2) · 3/2, as the core relabels it.
      A: 3e4,
      C: 1.2,
      D: 1.3,
    });
  });

  test("explicit DPB puts the valence band first, and measures from it", () => {
    // Without VB₁, CB₂ and VB₃ are left: VB₃ becomes band 1.
    const edit = removeBand({
      model: "tpb",
      bands: THREE,
      values: THREE_VALUES,
      scattering: "acPh",
      index: 0,
    });
    expect(edit?.newReference).toBe(3);
    expect(edit?.bands).toEqual([band("vb", 4), band("cb", 1)]);
    expect(edit?.values).toMatchObject({
      mu_300_k: 200 + 1400,
      band_offset_k: 1000 + 1400,
      m1: 0.5 * 4,
      mass_ratio: 2 / 4,
      B: 3 / 6,
      // Band 3's channel: 4e4 · (4/2) · 6/4.
      A: 1.2e5,
    });
  });

  test("two bands to one: the band left keeps its type in its mass's sign, and its valleys in its mass", () => {
    const edit = removeBand({
      model: "dpb",
      bands: [band("vb", 1), band("cb", 8)],
      values: {
        fermi_energy: -50,
        m1: 0.5,
        mass_ratio: 2,
        band_offset_k: 900,
        B: 1,
      },
      scattering: "acPh",
      index: 0,
    });
    expect(edit?.model).toBe("spb");
    expect(edit?.newReference).toBe(2);
    // 950 K below the CB left there are no carriers at 0 K, so E_F starts just inside it.
    expect(edit?.values.fermi_energy).toBe(100);
    // m₂ = 1 mₑ, with N₂ = 8 valleys: 8^(2/3) = 4.
    expect(edit?.values.band_mass).toBeCloseTo(4, 12);
    const valence = removeBand({
      model: "dpb",
      bands: [band("vb", 1), band("cb", 1)],
      values: {
        fermi_energy: -50,
        m1: 0.5,
        mass_ratio: 2,
        band_offset_k: 900,
        B: 1,
      },
      scattering: "acPh",
      index: 1,
    });
    expect(valence?.values).toEqual({ fermi_energy: -50, band_mass: -0.5 });
  });

  test("without the Kane band, Kane + parabolic becomes one parabolic band", () => {
    const edit = removeBand({
      model: "kpb",
      bands: [band("vb", 1, "kane"), band("vb", 1)],
      values: {
        fermi_energy: -100,
        "b1.mass_me": 0.3,
        "b2.mass_ratio": 2,
        "b2.edge_offset_k": -200,
        kane_gap_ev: 0.4,
      },
      scattering: "acPh",
      index: 0,
    });
    expect(edit?.model).toBe("spb");
    // 100 K above the VB left, E_F would leave it without carriers.
    expect(edit?.values).toEqual({ fermi_energy: -100, band_mass: -0.6 });
  });

  test("DPB filled by μ at 300 K hands it on as E_F", () => {
    const edit = removeBand({
      model: "dpb",
      bands: [band("vb"), band("cb")],
      values: { mu_300_k: -70, m1: 0.5, mass_ratio: 2, band_offset_k: 900 },
      scattering: "acPh",
      index: 1,
    });
    expect(edit?.values).toEqual({ fermi_energy: -70, band_mass: -0.5 });
  });

  test("the last band cannot go", () => {
    expect(
      removeBand({
        model: "spb",
        bands: [band("cb")],
        values: { band_mass: 1 },
        scattering: "acPh",
        index: 0,
      }),
    ).toBeNull();
  });
});

describe("addBand", () => {
  test("one band gets a band of the other type, and keeps its own values as band 1", () => {
    const edit = addBand(
      "spb",
      [band("vb")],
      { band_mass: -0.7, fermi_energy: -30, C: 2 },
      "acPhDis",
    );
    expect(edit).toEqual({
      model: "dpb",
      bands: [band("vb"), band("cb")],
      values: { mu_300_k: -30, m1: 0.7, C: 2 },
      newReference: null,
      // Band 2 starts from DPB's defaults, not from what DPB held before.
      fresh: ["mass_ratio", "band_offset_k", "B", "D"],
    });
  });

  test("after a conduction band, explicit DPB takes another conduction band", () => {
    expect(
      addBand("spb", [band("cb")], { band_mass: 1 }, "acPh")?.bands,
    ).toEqual([band("cb"), band("cb")]);
  });

  test("a third band is of the other type, and makes every band parabolic", () => {
    const edit = addBand(
      "kpb",
      [band("vb", 1, "kane"), band("cb", 2)],
      {
        fermi_energy: 10,
        "b1.mass_me": 0.3,
        "b2.edge_offset_k": 500,
        kane_gap_ev: 0.4,
      },
      "acPh",
    );
    expect(edit?.model).toBe("tpb");
    expect(edit?.bands).toEqual([band("vb"), band("cb", 2), band("vb")]);
    expect(edit?.values).toEqual({
      fermi_energy: 10,
      "b1.mass_me": 0.3,
      "b2.edge_offset_k": 500,
    });
    expect(edit?.fresh).toEqual([
      "b3.edge_offset_k",
      "b3.mass_ratio",
      "b3.weight",
      "b3.crossover_ratio",
    ]);
  });

  test("not past three bands", () => {
    expect(addBand("tpb", THREE, THREE_VALUES, "acPh")).toBeNull();
  });
});

test("the model a set of bands makes", () => {
  expect(modelOfBands([band("vb")])).toBe("spb");
  expect(modelOfBands([band("vb", 1, "kane")])).toBe("skb");
  expect(modelOfBands([band("vb"), band("cb")])).toBe("dpb");
  expect(modelOfBands([band("vb", 1, "kane"), band("cb")])).toBe("kpb");
  expect(modelOfBands(THREE)).toBe("tpb");
});
