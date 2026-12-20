import { expect, test } from "vitest";

import {
  bandCount,
  configurationOf,
  configurationTypes,
  flippedForType,
  mirroredBounds,
  modelForBands,
  shapeOf,
  singleBandType,
} from "./band-rows";

test("the rows choose the model, whose ids stay as they were", () => {
  expect(modelForBands(1, "parabolic")).toBe("spb");
  expect(modelForBands(1, "kane")).toBe("skb");
  expect(modelForBands(2, "parabolic")).toBe("dpb");
  expect(modelForBands(2, "kane")).toBe("kpb");
  expect(modelForBands(3, "parabolic")).toBe("tpb");
  expect(["spb", "skb", "dpb", "kpb", "tpb"].map(bandCount)).toEqual([
    1, 1, 2, 2, 3,
  ]);
  expect(shapeOf("skb")).toBe("kane");
  expect(shapeOf("dpb")).toBe("parabolic");
});

test("two bands map to explicit DPB's configurations, VB before CB", () => {
  expect(configurationOf("vb", "vb")).toBe("vb_vb");
  expect(configurationOf("vb", "cb")).toBe("vb_cb");
  expect(configurationOf("cb", "cb")).toBe("cb_cb");
  expect(configurationOf("cb", "vb")).toBeNull();
  expect(configurationTypes("cb_cb")).toEqual(["cb", "cb"]);
});

test("a single band's type is its mass sign, and the Kane E_F follows it", () => {
  expect(singleBandType(0.3)).toBe("cb");
  expect(singleBandType(-0.3)).toBe("vb");
  expect(singleBandType(0)).toBeNull();
  // SPB and SKB both need sign(m)·E_F > 0 for a chemical potential.
  expect(flippedForType({ band_mass: 0.3, fermi_energy: 50 }, "vb")).toEqual({
    band_mass: -0.3,
    fermi_energy: -50,
  });
  expect(flippedForType({ band_mass: 0.3 }, "cb")).toEqual({});
  expect(mirroredBounds({ lower: 0.01, upper: 100 })).toEqual({
    lower: -100,
    upper: -0.01,
  });
});
