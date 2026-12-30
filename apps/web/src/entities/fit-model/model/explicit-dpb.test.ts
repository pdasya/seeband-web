// @vitest-environment node
import { expect, test } from "vitest";

import { explicitDpbInputs, heldForFit } from "./explicit-dpb";
import type { Selection } from "./selection-state";
const selection: Selection = {
  model: "dpb",
  fitMode: "dpb_s_rho",
  scattering: "acPh",
  band1Degeneracy: 2,
  band2Degeneracy: 6,
  minTemperatureK: 100,
  maxTemperatureK: 800,
  parameterization: "explicit_density_v1",
  bandConfiguration: "cb_cb",
  netElectronDensityPerM3: 2e24,
};
const fixedDensity = selection;
test("explicit request identity includes configuration and signed SI density", () => {
  expect(explicitDpbInputs(selection)).toEqual({
    parameterization: "explicit_density_v1",
    band_configuration: "cb_cb",
    net_electron_density_per_m3: 2e24,
  });
  expect(explicitDpbInputs({ ...selection, model: "spb" })).toEqual({});
});
test("fixed-density sessions hold absolute mass unless released", () => {
  const hall = { ...selection, fitMode: "dpb_s_rho_rh" };
  expect(heldForFit(hall, [])).toEqual(["m1"]);
  expect(heldForFit({ ...hall, fitAbsoluteMass: true }, [])).toEqual([]);
});

test("absolute mass is held without R_H and fitted by default with it", () => {
  const selection = {
    ...fixedDensity,
    parameterization: "explicit_potential_v1" as const,
  };
  expect(heldForFit(selection, [])).toEqual(["m1"]);
  expect(
    heldForFit({ ...selection, fitAbsoluteMass: true }, ["mass_ratio"]),
  ).toEqual(["m1", "mass_ratio"]);
  expect(
    heldForFit({ ...selection, fitMode: "dpb_s_rho_rh" }, ["mass_ratio"]),
  ).toEqual(["mass_ratio"]);
  expect(
    heldForFit(
      { ...selection, fitMode: "dpb_s_rho_rh", fitAbsoluteMass: true },
      [],
    ),
  ).toEqual([]);
  expect(
    heldForFit(
      { ...selection, fitMode: "dpb_s_rho_rh", fitAbsoluteMass: false },
      [],
    ),
  ).toEqual(["m1"]);
});

test("Fermi representation omits legacy carrier constraints", () => {
  expect(
    explicitDpbInputs({
      ...selection,
      parameterization: "explicit_potential_v1",
    }),
  ).toEqual({
    parameterization: "explicit_potential_v1",
    band_configuration: "cb_cb",
  });
});

test("stored legacy Fermi carrier constraints remain explicit", () => {
  expect(
    explicitDpbInputs({
      ...selection,
      parameterization: "explicit_potential_v1",
      carrierType: "p",
    }),
  ).toHaveProperty("carrier_type", "p");
});
