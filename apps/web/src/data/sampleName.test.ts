// @vitest-environment node
import { describe, expect, test } from "vitest";

import { fileStem, sampleName } from "@/data/sampleName";
import { STRINGS } from "@/strings";

const file = (name: string) => ({ source: { kind: "file" as const, name } });

describe("sampleName", () => {
  test("no data give no name", () => {
    expect(sampleName({})).toBeNull();
  });

  test("one file gives its name without the extension", () => {
    expect(sampleName({ seebeck: file("BCSO_858.csv") })).toEqual({
      name: "BCSO_858",
      full: "BCSO_858.csv",
    });
  });

  test("one file loaded for several quantities is named once", () => {
    expect(
      sampleName({
        seebeck: file("YMZBS10.txt"),
        resistivity: file("YMZBS10.txt"),
      }),
    ).toEqual({ name: "YMZBS10", full: "YMZBS10.txt" });
  });

  test("separate files give the start their names share", () => {
    expect(
      sampleName({
        seebeck: file("01_Fe2VAl09Si01_see.txt"),
        resistivity: file("01_Fe2VAl09Si01_rho.txt"),
        hall: file("01_Fe2VAl09Si01_hall.txt"),
      }),
    ).toEqual({
      name: "01_Fe2VAl09Si01",
      full: "01_Fe2VAl09Si01_see.txt, 01_Fe2VAl09Si01_rho.txt, 01_Fe2VAl09Si01_hall.txt",
    });
  });

  test("names that share too little give the first file's name", () => {
    expect(
      sampleName({
        seebeck: file("S_BCSO.txt"),
        resistivity: file("Sb2Te3 rho.txt"),
      }),
    ).toEqual({ name: "S_BCSO", full: "S_BCSO.txt, Sb2Te3 rho.txt" });
  });

  test("demo data give the demo's label", () => {
    expect(
      sampleName({ seebeck: { source: { kind: "demo", messageKey: "x" } } }),
    ).toEqual({ name: STRINGS.data.demoSource, full: STRINGS.data.demoSource });
  });
});

describe("fileStem", () => {
  test.each([
    ["Fe2V0.95Al1.05.csv", "Fe2V0.95Al1.05"],
    ["noextension", "noextension"],
    [".hidden", ".hidden"],
  ])("%s", (name, stem) => {
    expect(fileStem(name)).toBe(stem);
  });
});
