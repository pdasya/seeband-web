// @vitest-environment node
import { describe, expect, test } from "vitest";

import { MEASUREMENT_STRINGS } from "../config/strings";
import { fileStem, sampleName } from "./sample-name";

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
      full: "01_Fe2VAl09Si01_see.txt\n01_Fe2VAl09Si01_rho.txt\n01_Fe2VAl09Si01_hall.txt",
    });
  });

  test("names that share too little show each", () => {
    expect(
      sampleName({
        seebeck: file("S_BCSO.txt"),
        resistivity: file("Sb2Te3 rho.txt"),
      }),
    ).toEqual({
      name: "S_BCSO · Sb2Te3 rho",
      full: "S_BCSO.txt\nSb2Te3 rho.txt",
    });
  });

  test.each([
    ["BCSO858_S.csv", "BCSO859_rho.csv", "BCSO858_S · BCSO859_rho"],
    ["Sample1_S.csv", "Sample12_rho.csv", "Sample1_S · Sample12_rho"],
    [
      "Fe2VAl09Si01_see.txt",
      "Fe2VAl09Si02_rho.txt",
      "Fe2VAl09Si01_see · Fe2VAl09Si02_rho",
    ],
    ["Fe2VAl_S.txt", "Fe2VAl09Si01_rho.txt", "Fe2VAl_S · Fe2VAl09Si01_rho"],
    ["Fe2VAl.txt", "Fe2VAl_rho.txt", "Fe2VAl"],
    ["BCSO_858_S.csv", "BCSO_859_rho.csv", "BCSO_858_S · BCSO_859_rho"],
    ["Fe2VAl_01_S.txt", "Fe2VAl_02_rho.txt", "Fe2VAl_01_S · Fe2VAl_02_rho"],
    ["BCSO_858_S.csv", "BCSO_858_rho.csv", "BCSO_858"],
    ["03_AWI32_SI_see.txt", "03_AWI32_SI_RH.txt", "03_AWI32_SI"],
  ])(
    "a shared start is followed only by the quantity: %s + %s",
    (one, two, name) => {
      expect(
        sampleName({ seebeck: file(one), resistivity: file(two) })?.name,
      ).toBe(name);
    },
  );

  test("an empty file name gives no name", () => {
    expect(sampleName({ seebeck: file("  ") })).toBeNull();
  });

  test("demo data beside a file show both", () => {
    expect(
      sampleName({
        seebeck: { source: { kind: "demo", messageKey: "x" } },
        resistivity: file("BCSO_858.csv"),
      })?.name,
    ).toBe(`${MEASUREMENT_STRINGS.data.demoSource} · BCSO_858`);
  });

  test("demo data give the demo's label", () => {
    expect(
      sampleName({ seebeck: { source: { kind: "demo", messageKey: "x" } } }),
    ).toEqual({
      name: MEASUREMENT_STRINGS.data.demoSource,
      full: MEASUREMENT_STRINGS.data.demoSource,
    });
  });
});

describe("fileStem", () => {
  test.each([
    ["Fe2V0.95Al1.05.csv", "Fe2V0.95Al1.05"],
    ["Fe2V0.95Al1.05", "Fe2V0.95Al1.05"],
    ["run 2.dat", "run 2"],
    ["noextension", "noextension"],
    [".hidden", ".hidden"],
  ])("%s", (name, stem) => {
    expect(fileStem(name)).toBe(stem);
  });
});
