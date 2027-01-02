// @vitest-environment node
import { describe, expect, test } from "vitest";

import type { Schema } from "@shared/api";

import { SESSION_STRINGS } from "../config/strings";
import type { FitRun, FitState } from "../model/store";
import { done, ENGINE, mode, RESULT } from "./engine-e7.fixture";
import {
  carrierTypesTie,
  type EngineReport,
  engineReport,
  fitChi2,
  fitInterpolated,
  notDescribedText,
  reducedChi2,
  searchFacts,
  solutionTable,
  startText,
  statedErrorChi2,
  twoStepNote,
  uncertainties,
} from "./engine-summary";

describe("engineReport", () => {
  test("is the engine's report of a finished fit, and nothing for any other", () => {
    expect(engineReport(done)).toBe(ENGINE);
    expect(engineReport({ status: "idle" })).toBeNull();
    expect(
      engineReport({
        status: "done",
        result: {
          ...RESULT,
          diagnostics: null,
        } as unknown as Schema<"FitResponse">,
      }),
    ).toBeNull();
    expect(
      engineReport({ status: "done", result: { ...RESULT, status: "failed" } }),
    ).toBeNull();
  });
});

describe("reducedChi2", () => {
  test("gives χ²/dof with χ², the degrees of freedom and what the value says", () => {
    const { value, detail } = reducedChi2(ENGINE);
    expect(value).toBe("0,19");
    expect(detail).toContain("12,64");
    expect(detail).toContain("66 degrees of freedom");
    expect(detail).toContain("smaller than the stated errors");
    expect(reducedChi2({ ...ENGINE, reduced_chi2: 1.1 }).detail).toContain(
      "about the size of the stated errors",
    );
    expect(reducedChi2({ ...ENGINE, reduced_chi2: 5 }).detail).toContain(
      "do not describe these data",
    );
  });

  test("says for a verified fit which errors χ² is under and that the fit did not minimise it", () => {
    const stated = {
      errors: { seebeck: 0.05, resistivity: 0.05 },
      error_floors: { seebeck: 1e-6, resistivity: 1e-9 },
      chi2: 1359.4,
      dof: 555,
      reduced_chi2: 2.449,
      chi2_by_quantity: { seebeck: 577.9, resistivity: 781.5 },
    };
    const { value, detail } = reducedChi2(stated, true);
    expect(value).toBe("2,4");
    expect(detail).toContain("555 degrees of freedom");
    expect(detail).toContain("documented errors (5 % S, 5 % ρ)");
    expect(detail).toContain("not this χ²");
    expect(detail).toContain("stopped away from this χ²'s minimum");
    expect(reducedChi2(ENGINE).detail).not.toContain("not this χ²");
    expect(
      reducedChi2({ ...stated, left_out: ["hall"] }, true).detail,
    ).toContain("R_H measured as 0 at every point, not counted");
    expect(
      reducedChi2({ ...stated, reduced_chi2: null, dof: 0 }, true).detail,
    ).toContain("not this χ²");
  });

  test("has no value without degrees of freedom", () => {
    expect(reducedChi2({ ...ENGINE, reduced_chi2: null, dof: 0 }).value).toBe(
      "—",
    );
  });
});

describe("uncertainties", () => {
  test("gives the span between solutions where they differ, else one standard error", () => {
    const found = uncertainties(done, mode, "acPh");
    // In the units on screen: eV for the energies in K.
    expect(found.get("mu_300_k")).toEqual({
      kind: "range",
      low: expect.closeTo(-0.1237, 4),
      high: expect.closeTo(0.0805, 4),
      lowOpen: false,
      highOpen: false,
      source: "solutions",
    });
    expect(found.get("b2.mass_ratio")).toEqual({
      kind: "error",
      error: expect.closeTo(8.296, 2),
    });
    // Neither a span nor an error: nothing to show.
    expect(found.has("b3.weight")).toBe(false);
    expect(uncertainties({ status: "idle" }, mode, "acPh").size).toBe(0);
  });

  test("gives a band offset's profile range in place of its span or error, open at a bound", () => {
    const profiled = {
      ...done,
      result: {
        ...RESULT,
        diagnostics: {
          ...RESULT.diagnostics,
          engine: {
            ...ENGINE,
            profiles: {
              "b3.edge_offset_k": {
                lower: -18101.4,
                upper: 34999.0,
                lower_limit: "chi2",
                upper_limit: "bound",
                threshold: 4,
                points: [],
                lower_chi2: 12.6,
              },
            },
          },
        },
      },
    } as FitState;
    expect(
      uncertainties(profiled, mode, "acPh").get("b3.edge_offset_k"),
    ).toEqual({
      kind: "range",
      low: expect.closeTo(-1.56, 2),
      high: expect.closeTo(3.016, 3),
      lowOpen: false,
      highOpen: true,
      source: "fit",
    });
  });
  test("gives a nested grid's window range for Δ in place of its profile", () => {
    const grid = {
      ...done,
      result: {
        ...RESULT,
        diagnostics: {
          ...RESULT.diagnostics,
          engine: {
            ...ENGINE,
            nested: {
              points: 40,
              refined: 3,
              band_2_kept: true,
              chi2_far: 120,
              chi2_chosen: 30,
              chi2_threshold: 12,
              searched: { "b3.edge_offset_k": [-4000, 4000] },
              window: { "b3.edge_offset_k": [-1740.8, -580.27] },
              window_open: { "b3.edge_offset_k": [false, false] },
              elapsed_s: 20,
            },
          },
        },
      },
    } as FitState;
    expect(uncertainties(grid, mode, "acPh").get("b3.edge_offset_k")).toEqual({
      kind: "range",
      low: expect.closeTo(-0.15, 3),
      high: expect.closeTo(-0.05, 3),
      lowOpen: false,
      highOpen: false,
      source: "seebeck",
    });
    const engine =
      grid.status === "done" ? grid.result.diagnostics?.engine : null;

    if (engine?.nested == null) {
      throw new Error("no grid");
    }
    // A window that reaches an end of the searched grid is open there.
    const edge = {
      ...grid,
      result: {
        ...RESULT,
        diagnostics: {
          ...RESULT.diagnostics,
          engine: {
            ...engine,
            nested: {
              ...engine.nested,
              window: { "b3.edge_offset_k": [-4000, -580.27] },
              window_open: { "b3.edge_offset_k": [true, false] },
            },
          },
        },
      },
    } as FitState;
    expect(
      uncertainties(edge, mode, "acPh").get("b3.edge_offset_k"),
    ).toMatchObject({
      low: expect.closeTo(-0.3447, 4),
      lowOpen: true,
      highOpen: false,
    });
    const net = (
      window: Record<string, number[]>,
      open: readonly [boolean, boolean] = [true, true],
    ) =>
      ({
        ...grid,
        result: {
          ...RESULT,
          diagnostics: {
            ...RESULT.diagnostics,
            engine: {
              ...engine,
              nested: {
                ...engine.nested,
                search: "net",
                proposals: 32,
                window,
                window_open: { "b3.edge_offset_k": open },
              },
            },
          },
        },
      }) as unknown as FitState;
    // The neural net's χ² window; without one, no narrower local error takes its place.
    // Each end is marked on its own.
    for (const open of [
      [true, true],
      [false, false],
      [true, false],
      [false, true],
    ] as const) {
      expect(
        uncertainties(
          net({ "b3.edge_offset_k": [-1740.8, -580.27] }, open),
          mode,
          "acPh",
        ).get("b3.edge_offset_k"),
      ).toMatchObject({
        low: expect.closeTo(-0.15, 3),
        high: expect.closeTo(-0.05, 3),
        lowOpen: open[0],
        highOpen: open[1],
        source: "seebeck",
      });
    }
    expect(
      uncertainties(net({}), mode, "acPh").get("b3.edge_offset_k"),
    ).toBeUndefined();
  });
});

describe("solutionTable", () => {
  test("puts the best and each other solution side by side over the fitted parameters", () => {
    const table = solutionTable(done, mode, "acPh");
    expect(table?.columns.map(({ label }) => label)).toEqual([
      "Best",
      "Solution 2",
      "Solution 3",
    ]);
    expect(table?.columns.map(({ status }) => status)).toEqual([
      "refined",
      "refined",
      "exact_twin",
    ]);
    expect(table?.columns[0]?.chi2).toBe("Δχ² 0");
    expect(table?.columns[1]?.chi2).toBe("Δχ² +0,0658");
    expect(table?.columns[1]?.start).toBe("from your start");
    // A twin is the best relabelled, so it names the best, not a start.
    expect(table?.columns[2]?.start).toBe("twin of Best");
    const names = table?.rows.map(({ name }) => name);
    expect(names).toContain("A");
    expect(names).not.toContain("F");
    expect(names).not.toContain("b1.crossover_ratio");
    const energy = table?.rows.find(({ name }) => name === "mu_300_k");
    expect(energy?.varies).toBe(true);
    expect(energy?.values).toEqual(["-0,1237", "-0,07173", "0,0805"]);
    expect(table?.rows.find(({ name }) => name === "A")?.varies).toBe(false);
  });

  test("calls only a converged refinement refined, and keeps the sign of Δχ²", () => {
    const [first, second] = ENGINE.alternatives;
    const fit = {
      status: "done",
      result: {
        ...RESULT,
        status: "budget_reached",
        diagnostics: {
          engine: {
            ...ENGINE,
            alternatives: [
              { ...first, status: "budget_reached", chi2: 12.0 },
              { ...second, status: "stalled" },
            ],
          },
        },
      },
    } as unknown as FitState;
    const columns = solutionTable(fit, mode, "acPh")?.columns;
    expect(columns?.map(({ status }) => status)).toEqual([
      "cut_short",
      "cut_short",
      "stalled",
    ]);
    expect(columns?.[1]?.chi2).toBe("Δχ² -0,6434");
  });

  test("is nothing for a result that is not the engine's", () => {
    expect(solutionTable({ status: "idle" }, mode, "acPh")).toBeNull();
  });
});

describe("searchFacts", () => {
  test("gives χ² per quantity of the final curves, where the fit has it", () => {
    const facts = searchFacts(
      {
        ...ENGINE,
        curve_chi2: {
          chi2: 660,
          reduced_chi2: 10,
          by_quantity: { seebeck: 100, resistivity: 500, hall: 60 },
        },
      },
      (q) => q,
    );

    expect(facts[2]?.value).toBe(
      "seebeck 100/25 · resistivity 500/25 · hall 60/25",
    );
  });

  test("says how the search went, the error model, χ²/n and runs, untested runs included", () => {
    const facts = searchFacts(ENGINE, (q) => q);
    expect(facts[0]?.value).toBe(
      "9 of 9 starts refined, 37,04 s of the 150 s budget, seed 1",
    );
    expect(facts[1]?.value).toContain("5 % seebeck");
    expect(facts[1]?.value).toContain("of the model curve");
    expect(facts[2]?.value).toBe(
      "seebeck 3,7/25 · resistivity 3,494/25 · hall 5,45/25",
    );
    expect(facts[3]?.value).toBe(
      "seebeck 15 (13,48 expected) · resistivity 11 (13,48 expected) · hall not tested",
    );
  });
});

test("searchFacts sums up a nested grid in place of the starts", () => {
  const facts = searchFacts(
    {
      ...ENGINE,
      nested: {
        points: 40,
        refined: 3,
        band_2_kept: true,
        chi2_far: 120,
        chi2_chosen: 30,
        chi2_threshold: 12,
        searched: {},
        window: {},
        window_open: {},
        elapsed_s: 21.5,
      },
    },
    (q) => q,
  );
  expect(facts[0]?.value).toBe(
    "Grid of 40 band 2 layouts, 3 best refined, 21,5 s",
  );
});

test("searchFacts names the neural net and says when it gave no layouts", () => {
  const net = (proposals: number) =>
    searchFacts(
      {
        ...ENGINE,
        nested: {
          points: proposals + 1,
          refined: 2,
          band_2_kept: true,
          chi2_far: 120,
          chi2_chosen: 30,
          chi2_threshold: 12,
          searched: {},
          window: {},
          window_open: {},
          elapsed_s: 21.5,
          search: "net",
          proposals,
        },
      },
      (q) => q,
    )[0]?.value;
  expect(net(32)).toBe(
    "Neural net: 32 band 2 layouts, 2 starts refined, 21,5 s",
  );
  expect(net(0)).toBe(
    "Neural net gave no band 2 layouts; start values fitted, 21,5 s",
  );
});

test("startText names the user's start and each Latin-hypercube start from 1", () => {
  expect(startText("start", 9)).toBe("from your start");
  expect(startText("lhs[0]", 9)).toBe("start 1 of 8");
  expect(startText("other", 9)).toBe("other");
  expect(startText("type n", 9)).toBe("n-type fit");
});

test("both carrier types tie only when the engine left the type open", () => {
  const [solution] = ENGINE.alternatives;
  const tied = (status: "not_determined" | "converged", start: string) =>
    ({
      ...RESULT,
      status,
      diagnostics: {
        ...RESULT.diagnostics,
        engine: { ...ENGINE, alternatives: [{ ...solution, start }] },
      },
    }) as unknown as Schema<"FitResponse">;
  expect(carrierTypesTie(tied("not_determined", "type p"))).toBe(true);
  expect(carrierTypesTie(tied("not_determined", "lhs[0]"))).toBe(false);
  expect(carrierTypesTie(tied("converged", "type p"))).toBe(false);
});

describe("statedErrorChi2", () => {
  const stated = {
    errors: { seebeck: 0.05 },
    error_floors: { seebeck: 1e-6 },
    chi2: 4,
    dof: 2,
    reduced_chi2: 2,
    chi2_by_quantity: { seebeck: 4 },
  };
  const verified = (status: string, engine: unknown): FitState =>
    ({
      status: "done",
      result: {
        ...RESULT,
        status,
        diagnostics: { ...RESULT.diagnostics, engine, stated_errors: stated },
      },
    }) as unknown as FitState;

  test("is the verified fit's χ² under the documented errors, whatever its status", () => {
    expect(statedErrorChi2(verified("converged", null))).toBe(stated);
    expect(statedErrorChi2(verified("stalled", null))).toBe(stated);
  });

  test("is nothing for an engine fit, a failed fit or no fit", () => {
    expect(statedErrorChi2(verified("converged", ENGINE))).toBeNull();
    expect(statedErrorChi2(verified("failed", null))).toBeNull();
    expect(statedErrorChi2({ status: "idle" })).toBeNull();
  });
});

describe("fitChi2", () => {
  test("an engine fit shows the χ² of its final curves, an older session the one it kept", () => {
    const tile = (engine: EngineReport) =>
      fitChi2(
        {
          status: "done",
          result: {
            ...RESULT,
            diagnostics: { ...RESULT.diagnostics, engine },
          },
        } as never,
        false,
      );
    const now = tile({
      ...ENGINE,
      curve_chi2: {
        chi2: 660,
        reduced_chi2: 10,
        by_quantity: { seebeck: 100, resistivity: 500, hall: 60 },
      },
    });

    expect(now?.value).toBe("10");
    expect(now?.detail).toContain("χ² 660 on 66 degrees of freedom");
    expect(now?.detail).not.toContain("older version");
    expect(tile(ENGINE)?.value).toBe("0,19");
    expect(tile(ENGINE)?.detail).toContain("older version");
    expect(tile({ ...ENGINE, error_model: "absolute" })?.detail).not.toContain(
      "older version",
    );
  });

  test("an engine fit shows its χ²/dof, but not on interpolated data", () => {
    expect(fitChi2(done, false)?.value).toBe(reducedChi2(ENGINE).value);
    expect(fitChi2(done, true)).toBeNull();
  });

  test("no finished fit has no tile", () => {
    expect(fitChi2({ status: "idle" }, false)).toBeNull();
  });
});

describe("fitInterpolated", () => {
  const run = (enabled: boolean) =>
    ({ result: RESULT, interpolation: { enabled } }) as unknown as FitRun;

  test("a finished fit takes the switch as it was when the fit started", () => {
    expect(fitInterpolated(done, [run(true)], false)).toBe(true);
    expect(fitInterpolated(done, [run(false)], true)).toBe(false);
  });

  test("a fit the runs do not hold, as a restored one, takes the switch", () => {
    expect(fitInterpolated(done, [], true)).toBe(true);
    expect(fitInterpolated(done, [], false)).toBe(false);
  });
});

test("χ² per quantity is not tested on interpolated data", () => {
  const facts = (interpolated: boolean) =>
    searchFacts(ENGINE, (q) => q, interpolated).find(
      ({ label }) => label === SESSION_STRINGS.results.engine.chi2PerQuantity,
    )?.value;
  expect(facts(false)).not.toContain("not tested");
  expect(facts(true)).toMatch(/not tested/);
});

describe("twoStepNote", () => {
  const rows = [
    { name: "mu_300_k", symbol: "μ" },
    { name: "band_offset_k", symbol: "Δ" },
    { name: "mass_ratio", symbol: "m_2/m_1" },
    { name: "A", symbol: "A" },
  ];
  test("names what S set, in the table's order", () => {
    const engine: EngineReport = {
      ...ENGINE,
      band_parameters_from: "seebeck",
      conditional_on: ["mass_ratio", "band_offset_k", "mu_300_k"],
    };
    expect(
      twoStepNote({ engine, rows, bands: 2, scattering: "acPh", held: [] }),
    ).toBe(
      "μ, Δ and m_2/m_1 come from S alone, assuming every band scatters alike; the other values and their ± take them as fixed.",
    );
  });
  test("one band, one parameter", () => {
    const engine: EngineReport = {
      ...ENGINE,
      band_parameters_from: "seebeck",
      conditional_on: ["mu_300_k"],
    };
    expect(
      twoStepNote({ engine, rows, bands: 1, scattering: "acPh", held: [] }),
    ).toBe(
      "μ comes from S alone; the other values and their ± take it as fixed.",
    );
  });
  test("ionized impurities keep the weights as started", () => {
    const engine: EngineReport = {
      ...ENGINE,
      band_parameters_from: "seebeck",
      conditional_on: ["mu_300_k"],
    };
    expect(
      twoStepNote({ engine, rows, bands: 3, scattering: "ionized", held: [] }),
    ).toBe(
      "μ comes from S alone, with the bands' channel factors as started; the other values and their ± take it as fixed.",
    );
  });
  test("held weights", () => {
    const engine: EngineReport = {
      ...ENGINE,
      band_parameters_from: "seebeck",
      conditional_on: ["mu_300_k", "band_offset_k"],
    };
    expect(
      twoStepNote({ engine, rows, bands: 2, scattering: "acPh", held: ["B"] }),
    ).toBe(
      "μ and Δ come from S alone, with the held weights kept and the others alike; the other values and their ± take them as fixed.",
    );
  });
  test("a generic note without the parameters", () => {
    const engine: EngineReport = { ...ENGINE, band_parameters_from: "seebeck" };
    expect(
      twoStepNote({ engine, rows, bands: 1, scattering: "acPh", held: [] }),
    ).toBe(
      "The band parameters come from S alone; the other values and their ± take them as fixed.",
    );
  });
  test("nothing for a joint fit", () => {
    expect(
      twoStepNote({
        engine: ENGINE,
        rows,
        bands: 2,
        scattering: "acPh",
        held: [],
      }),
    ).toBeNull();
  });
});

describe("notDescribedText", () => {
  const fitWith = (diagnostics: object): FitState =>
    ({
      ...done,
      result: {
        ...RESULT,
        status: "converged",
        diagnostics: { ...RESULT.diagnostics, ...diagnostics },
      },
    }) as unknown as FitState;
  const curve = (chi2: number, points = 10) => ({
    chi2,
    points,
    runs: 5,
    expected_runs: 5,
    runs_z: 0,
  });
  const engineFit = (adequacy: object, by_quantity?: object) =>
    fitWith({
      engine: {
        ...ENGINE,
        adequacy,
        curve_chi2:
          by_quantity === undefined
            ? null
            : { chi2: 1, reduced_chi2: 1, by_quantity },
      },
    });

  test("names the curves with more than 2 of χ² per point, in order", () => {
    expect(
      notDescribedText(
        engineFit({
          hall: curve(21),
          resistivity: curve(20),
          seebeck: curve(900),
        }),
      ),
    ).toBe("S, R_H not described");
    expect(
      notDescribedText(
        engineFit({ seebeck: curve(20), resistivity: curve(3) }),
      ),
    ).toBeNull();
    expect(notDescribedText(engineFit({ seebeck: curve(9, 0) }))).toBeNull();
  });

  test("goes by the χ² of the curves shown", () => {
    expect(
      notDescribedText(engineFit({ seebeck: curve(5) }, { seebeck: 50 })),
    ).toBe("S not described");
  });

  test("reads a fit of the verified method, and claims nothing of one that does not say", () => {
    const stated = (points_counted?: object) =>
      fitWith({
        engine: null,
        stated_errors: {
          errors: {},
          error_floors: {},
          chi2: 60,
          dof: 18,
          reduced_chi2: 3.3,
          chi2_by_quantity: { seebeck: 10, resistivity: 50 },
          ...(points_counted === undefined ? {} : { points_counted }),
        },
      });
    expect(notDescribedText(stated({ seebeck: 10, resistivity: 10 }))).toBe(
      "ρ not described",
    );
    expect(notDescribedText(stated())).toBeNull();
    expect(
      notDescribedText(fitWith({ engine: null, stated_errors: null })),
    ).toBeNull();
    expect(notDescribedText({ status: "idle" })).toBeNull();
  });
});
