import { expect, test } from "vitest";

import {
  offsetSymbol,
  searchedBand,
  searchedBands,
} from "@entities/fit-model/@x/session";

import { SESSION_STRINGS } from "../config/strings";

const text = SESSION_STRINGS.results.engine;

test("the searched bands default to 2 and 3 for a response without them", () => {
  expect(searchedBands({})).toEqual([2, 3]);
  expect(searchedBands({ bands_searched: [] })).toEqual([2, 3]);
  expect(searchedBands({ bands_searched: [1, 3] })).toEqual([1, 3]);
});

test("a two-band fit searched band 2 unless KPB's majority band was band 2", () => {
  expect(searchedBand({})).toBe(2);
  expect(searchedBand({ bands_searched: [1] })).toBe(1);
  expect(SESSION_STRINGS.results.log.nestedFar(1)).toBe("Band 1 far away");
  expect(text.noneGrid(false, 1, "E₂ − E₁")).toBe(
    "Band 1 is not needed, so no layout of it is reported.",
  );
  expect(offsetSymbol({ searched: { band_offset_k: [0, 1] } })).toBe("Δ");
  expect(offsetSymbol({ searched: { "b2.edge_offset_k": [0, 1] } })).toBe(
    "E₂ − E₁",
  );
});

test("the other-solutions line claims no range for bands that did not settle", () => {
  expect(text.noneGrids([2, 3], [2, 3], false)).toBe(
    "Bands 2 and 3 moved each other between grids, so no layout of them is reported.",
  );
  expect(text.noneGrids([1, 3], [3], true)).toBe(
    "Other band 3 layouts with a χ² as good are the ± range of its Δ and mass ratio.",
  );
  expect(text.noneGrids([1, 3], [], true)).toBe(
    "Bands 1 and 3 are not needed, so no layout of them is reported.",
  );
});

test("the export line says when the bands did not settle", () => {
  expect(
    SESSION_STRINGS.fit.algorithm.bandsFromGrids({
      points: 180,
      searched: [2, 3],
      kept: [2, 3],
      settled: false,
      symbols: "S",
    }),
  ).toBe(
    "Bands 2 and 3 placed one at a time on grids of 180 offsets and mass ratios by the χ² of S; kept: 2, 3; places not settled",
  );
});
