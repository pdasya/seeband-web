import { describe, expect, it } from "vitest";

import {
  bulkLaw,
  bulkLaws,
  grainBoundariesOffered,
  hasGrainBoundaries,
  withGrainBoundaries,
} from "@model/grain-boundary";

const OFFERED = [
  "acPh",
  "dis",
  "acPhDis",
  "ionized",
  "acPhGB",
  "disGB",
  "acPhDisGB",
];

describe("grain boundaries as a switch", () => {
  it("lists the bulk laws only", () => {
    expect(bulkLaws(OFFERED)).toEqual(["acPh", "dis", "acPhDis", "ionized"]);
  });

  it("reads the bulk law and the switch from a scattering id", () => {
    expect(bulkLaw("acPhDisGB", OFFERED)).toBe("acPhDis");
    expect(bulkLaw("acPh", OFFERED)).toBe("acPh");
    expect(hasGrainBoundaries("disGB", OFFERED)).toBe(true);
    expect(hasGrainBoundaries("dis", OFFERED)).toBe(false);
    expect(hasGrainBoundaries(null, OFFERED)).toBe(false);
  });

  it("is off for ionized impurities and where the mode has no variant", () => {
    expect(grainBoundariesOffered("ionized", OFFERED)).toBe(false);
    expect(withGrainBoundaries("ionized", true, OFFERED)).toBe("ionized");
    expect(withGrainBoundaries("acPh", true, ["acPh", "dis"])).toBe("acPh");
  });

  it("keeps the switch across bulk laws that have it", () => {
    expect(withGrainBoundaries("dis", true, OFFERED)).toBe("disGB");
    expect(withGrainBoundaries("acPhDis", false, OFFERED)).toBe("acPhDis");
  });
});
