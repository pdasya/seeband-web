// @vitest-environment node
import { describe, expect, test } from "vitest";

import {
  engineReport,
  reducedChi2,
  searchFacts,
  solutionTable,
  startText,
  uncertainties,
} from "@/model/engineSummary";
import { done, ENGINE, mode, RESULT } from "@/model/engineE7.fixture";
import type { FitResult, FitState } from "@/session/store";

describe("engineReport", () => {
  test("is the engine's report of a finished fit, and nothing for any other", () => {
    expect(engineReport(done)).toBe(ENGINE);
    expect(engineReport({ status: "idle" })).toBeNull();
    expect(
      engineReport({
        status: "done",
        result: { ...RESULT, diagnostics: null } as unknown as FitResult,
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
    expect(found.get("fermi_energy")).toEqual({
      text: "-0,1237 to 0,0805 eV",
      varies: true,
    });
    expect(found.get("b2.mass_ratio")).toEqual({
      text: "± 8,296",
      varies: false,
    });
    // Neither a span nor an error: nothing to show.
    expect(found.has("b3.weight")).toBe(false);
    expect(uncertainties({ status: "idle" }, mode, "acPh").size).toBe(0);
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
    expect(table?.columns[1]?.chi2).toBe("Δχ² +0,0658");
    expect(table?.columns[1]?.start).toBe("from your start");
    // A twin is the best relabelled, so it names the best, not a start.
    expect(table?.columns[2]?.start).toBe("twin of Best");
    const names = table?.rows.map(({ name }) => name);
    expect(names).toContain("A");
    expect(names).not.toContain("F");
    expect(names).not.toContain("b1.crossover_ratio");
    const energy = table?.rows.find(({ name }) => name === "fermi_energy");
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

test("startText names the user's start and each Latin-hypercube start from 1", () => {
  expect(startText("start", 9)).toBe("from your start");
  expect(startText("lhs[0]", 9)).toBe("start 1 of 8");
  expect(startText("other", 9)).toBe("other");
});
