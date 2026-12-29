// @vitest-environment node
import { describe, expect, test } from "vitest";

import { MODELS } from "@e2e/support/models";
import type { Schema } from "@shared/api";

import type { FitState } from "../model/store";
import { ENGINE } from "./engine-e7.fixture";
import { fitLog } from "./fit-log";

const modes = (MODELS.models as Schema<"ModelResponse">[]).flatMap(
  ({ fit_modes: fitModes }) => fitModes,
);
const modeOf = (id: string) =>
  modes.find((mode) => mode.id === id) as Schema<"FitModeResponse">;

const RESULT: Schema<"FitResponse"> = {
  algorithm: "verified-sequential-v2",
  parameters: {},
  status: "converged",
  iterations: 3,
  parameter_errors: {},
  parameter_status: {},
  at_bounds: [],
  known_issues: [],
  held: [],
};
const done = (result: Partial<Schema<"FitResponse">> = {}): FitState => ({
  status: "done",
  result: { ...RESULT, ...result },
});
const NET = { min_temperature_k: 300, max_temperature_k: 800 };

describe("fitLog", () => {
  test("an iterative fit: start, each stage of its loop, the stage after, and convergence", () => {
    expect(
      fitLog({
        mode: modeOf("dpb_s_rho_rh"),
        scattering: "acPh",
        fit: done(),
        startNet: NET,
      }),
    ).toEqual([
      {
        title: "Start values",
        text: "The neural net's guess, from its net for 300–800 K",
      },
      {
        title: "Fit to S",
        text: "Finds m₂/m₁, E_g, E_F, in each of 3 iterations",
      },
      { title: "Fit to ρ", text: "Finds A, B, in each of 3 iterations" },
      { title: "Fit to R_H", text: "Finds m₁" },
      {
        title: "Numerically settled",
        text: "The numerical stop criteria were met; physical adequacy and uncertainty have not been assessed.",
      },
    ]);
  });

  test("the scattering decides what the ρ fit finds", () => {
    const steps = fitLog({
      mode: modeOf("dpb_s_rho"),
      scattering: "dis",
      fit: done(),
      startNet: null,
    });
    expect(steps[0]?.text).toBe("The values on the fit screen");
    expect(steps[2]).toEqual({
      title: "Fit to ρ",
      text: "Finds F, G, in each of 3 iterations",
    });
  });

  test("a held parameter is found by no stage, and a stage with all held is left out", () => {
    const steps = fitLog({
      mode: modeOf("dpb_s_rho_rh"),
      scattering: "acPh",
      fit: done(),
      startNet: null,
      numerical: false,
      held: ["band_gap", "m1"],
    });
    expect(steps.map(({ text }) => text)).toContain(
      "Finds m₂/m₁, E_F, in each of 3 iterations",
    );
    expect(steps.some(({ title }) => title === "Fit to R_H")).toBe(false);
  });

  test("a single pass runs each stage once", () => {
    expect(
      fitLog({
        mode: modeOf("spb_s_rho"),
        scattering: "ionized",
        fit: done({ iterations: null }),
        startNet: null,
      }).slice(1),
    ).toEqual([
      { title: "Fit to S", text: "Finds E_F" },
      { title: "Fit to ρ", text: "Finds A" },
      {
        title: "Numerically settled",
        text: "The numerical stop criteria were met; physical adequacy and uncertainty have not been assessed.",
      },
    ]);
  });

  test("a mass the mode does not fit is left out", () => {
    const steps = fitLog({
      mode: modeOf("spb_s"),
      scattering: null,
      fit: done({ iterations: null }),
      startNet: null,
    });
    expect(steps.map(({ title }) => title)).toEqual([
      "Start values",
      "Fit to S",
      "Numerically settled",
    ]);
    expect(steps[1]?.text).toBe("Finds E_F");
  });

  test("the iteration limit says so, with the limit", () => {
    const steps = fitLog({
      mode: modeOf("dpb_s_rho"),
      scattering: "acPh",
      fit: done({ status: "iteration_limit", iterations: 1000 }),
      startNet: null,
    });
    expect(steps.at(-1)).toEqual({
      title: "Iteration limit",
      text: "The fit reached its limit of 1000 iterations before every parameter settled.",
    });
  });

  test("a stopped fit ran its loop only, and says where it stopped", () => {
    const stopped: FitState = {
      status: "stopped",
      iteration: 4,
      lastParameters: { band_gap: 900 },
    };
    expect(
      fitLog({
        mode: modeOf("dpb_s_rho_rh"),
        scattering: "acPh",
        fit: stopped,
        startNet: null,
      })
        .slice(1)
        .map(({ title, text }) => `${title}: ${text}`),
    ).toEqual([
      "Fit to S: Finds m₂/m₁, E_g, E_F, in each of 4 iterations",
      "Fit to ρ: Finds A, B, in each of 4 iterations",
      "Stopped: Stopped by the user after iteration 4.",
    ]);
  });

  test("one iteration is not plural", () => {
    expect(
      fitLog({
        mode: modeOf("dpb_s_rho"),
        scattering: "acPh",
        fit: done({ iterations: 1 }),
        startNet: null,
      })[1]?.text,
    ).toBe("Finds m₂/m₁, E_g, E_F, in each of 1 iteration");
  });
});

test("verified log distinguishes numerical settlement and stalled endpoints", () => {
  const mode = modeOf("dpb_s_rho");
  expect(
    fitLog({
      mode,
      scattering: "acPh",
      fit: done({ algorithm: "verified-sequential-v2" }),
      startNet: null,
    }).at(-1),
  ).toEqual({
    title: "Numerically settled",
    text: "The numerical stop criteria were met; physical adequacy and uncertainty have not been assessed.",
  });
  expect(
    fitLog({
      mode,
      scattering: "acPh",
      fit: done({ algorithm: "verified-sequential-v2", status: "stalled" }),
      startNet: null,
    }).at(-1)?.title,
  ).toBe("Numerical fit stalled");
});

test("the verified log names the bounds that limit a converged fit (#325)", () => {
  const diagnostics = {
    termination: "conditional_stage_optima",
    stage_consistent: true,
    evaluations: 40,
    recoveries: 0,
    objectives: {},
    optimality: {},
    residuals: {},
    unidentified: [],
    bound_limited: ["B", "D"],
  };
  expect(
    fitLog({
      mode: modeOf("dpb_s_rho"),
      scattering: "acPhDis",
      fit: done({ algorithm: "verified-sequential-v2", diagnostics }),
      startNet: null,
    }).at(-1),
  ).toEqual({
    title: "Settled at a bound",
    text: expect.stringMatching(
      /^The bounds of B, D hold this fit: the stage that fits each of them would still improve past its bound/,
    ) as unknown,
  });
});

test("an engine fit logs its starts and one joint fit, not the stages", () => {
  const steps = fitLog({
    mode: modeOf("spb_s_rho"),
    scattering: "acPh",
    fit: done({
      algorithm: "fit-engine-v1",
      iterations: null,
      diagnostics: {
        engine: { ...ENGINE, errors: { seebeck: 0.05, resistivity: 0.05 } },
      } as unknown as NonNullable<Schema<"FitResponse">["diagnostics"]>,
    }),
    startNet: null,
  });
  expect(steps.some(({ title }) => title === "Fit to S")).toBe(false);
  expect(steps[0]?.text).toBe(
    "The values on the fit screen. From these values and 8 spread starts, the shared engine refines each and keeps the lowest χ²",
  );
  expect(steps[1]).toEqual({
    title: "Fit to S, ρ together",
    text: "Finds E_F, A",
  });
  expect(steps).toHaveLength(3);
});

test("an engine log shows the two steps of a fit whose bands come from S", () => {
  const steps = fitLog({
    mode: modeOf("spb_s_rho"),
    scattering: "acPh",
    fit: done({
      algorithm: "fit-engine-v1",
      iterations: null,
      diagnostics: {
        engine: {
          ...ENGINE,
          errors: { seebeck: 0.05, resistivity: 0.05 },
          band_parameters_from: "seebeck",
          conditional_on: ["fermi_energy"],
        },
      } as unknown as NonNullable<Schema<"FitResponse">["diagnostics"]>,
    }),
    startNet: null,
  });

  expect(steps[1]).toEqual({ title: "Fit to S", text: "Finds E_F" });
  expect(steps[2]?.title).toBe("Fit to S, ρ together");
  expect(steps[2]?.text).not.toContain("E_F");
});

test("an engine log says that held values kept the bands off their search", () => {
  const titles = (message: string | null) =>
    fitLog({
      mode: modeOf("dpb_s_rho"),
      scattering: "acPh",
      fit: done({
        algorithm: "fit-engine-v1",
        iterations: null,
        message,
        diagnostics: {
          engine: { ...ENGINE, errors: { seebeck: 0.05, resistivity: 0.05 } },
        } as unknown as NonNullable<Schema<"FitResponse">["diagnostics"]>,
      }),
      startNet: null,
    }).map(({ title }) => title);

  expect(
    titles(
      "E_F(0) is held, so the bands were not searched on a grid: a two-step fit",
    ),
  ).toContain("Band places not searched");
  expect(titles(null)).not.toContain("Band places not searched");
});

test("an engine log leaves out the m₁ that explicit DPB holds for itself", () => {
  const base = modeOf("dpb_s_rho");
  const mass = base.parameters.find(({ name }) => name === "m_eff");

  if (mass === undefined) {
    throw new Error("no mass");
  }
  const mode = {
    ...base,
    parameters: [...base.parameters, { ...mass, name: "m1" }],
  };
  const result = done({
    algorithm: "fit-engine-v1",
    iterations: null,
    diagnostics: {
      engine: { ...ENGINE, errors: { seebeck: 0.05, resistivity: 0.05 } },
    } as unknown as NonNullable<Schema<"FitResponse">["diagnostics"]>,
  });
  const finds = (held: string[]) =>
    fitLog({
      mode,
      scattering: "acPh",
      fit: result,
      startNet: null,
      numerical: false,
      held,
    })[1]
      ?.text.replace("Finds ", "")
      .split(", ");
  expect(finds([])).toContain("m₁");
  expect(finds(["m1"])).not.toContain("m₁");
});

test("a nested DPB fit logs the far band, the grid, the refined minima and the choice", () => {
  const nested = (kept: boolean) =>
    done({
      algorithm: "fit-engine-v1",
      iterations: null,
      diagnostics: {
        engine: {
          ...ENGINE,
          errors: { seebeck: 0.05, resistivity: 0.05, hall: 0.1 },
          nested: {
            points: 40,
            refined: kept ? 3 : 0,
            band_2_kept: kept,
            chi2_far: 120,
            chi2_chosen: kept ? 30 : 118,
            chi2_threshold: 12,
            searched: {},
            window: {},
            window_open: {},
            elapsed_s: 20,
          },
        },
      } as unknown as NonNullable<Schema<"FitResponse">["diagnostics"]>,
    });
  const kept = fitLog({
    mode: modeOf("dpb_s_rho_rh"),
    scattering: "acPh",
    fit: nested(true),
    startNet: null,
  });
  expect(kept.map(({ title }) => title)).toEqual([
    "Start values",
    "Band 2 far away",
    "Grid of 40 band 2 layouts",
    expect.stringContaining("3") as unknown as string,
    "Chosen by χ² of S, R_H",
    expect.any(String) as unknown as string,
  ]);
  expect(kept[4]?.text).toBe("Band 2 lowers χ² enough to be kept");
  const dropped = fitLog({
    mode: modeOf("dpb_s_rho_rh"),
    scattering: "acPh",
    fit: nested(false),
    startNet: null,
  });
  expect(dropped).toHaveLength(5);
  expect(dropped[3]?.title).toBe("Chosen by χ² of S, R_H");
  expect(dropped[3]?.text).toBe(
    "Band 2 not needed: it does not lower χ² enough",
  );
});

test("a nested DPB fit from the neural net names the net, not a grid", () => {
  const result = done({
    algorithm: "fit-engine-v1",
    iterations: null,
    diagnostics: {
      engine: {
        ...ENGINE,
        errors: { seebeck: 0.05, resistivity: 0.05 },
        nested: {
          points: 33,
          refined: 2,
          band_2_kept: true,
          chi2_far: 120,
          chi2_chosen: 30,
          chi2_threshold: 12,
          searched: {},
          window: {},
          window_open: {},
          elapsed_s: 20,
          search: "net",
          proposals: 32,
        },
      },
    } as unknown as NonNullable<Schema<"FitResponse">["diagnostics"]>,
  });
  const log = fitLog({
    mode: modeOf("dpb_s_rho"),
    scattering: "acPh",
    fit: result,
    startNet: null,
  });
  expect(log[2]?.title).toBe("Neural net: 32 band 2 layouts");
  expect(log[2]?.text).toContain("Layouts proposed from the data");
  expect(log[3]?.text).toContain("free near each");
});

test("a nested KPB fit names band 1 when band 1 was the band searched", () => {
  const result = done({
    algorithm: "fit-engine-v1",
    iterations: null,
    diagnostics: {
      engine: {
        ...ENGINE,
        errors: { seebeck: 0.05, resistivity: 0.05 },
        nested: {
          points: 30,
          refined: 0,
          band_2_kept: false,
          chi2_far: 10,
          chi2_chosen: 10,
          chi2_threshold: 12,
          searched: {
            "b2.edge_offset_k": [-15000, -350],
            "b2.mass_ratio": [0.1, 10],
          },
          window: {},
          window_open: {},
          elapsed_s: 20,
          bands: 2,
          bands_searched: [1],
          bands_kept: [],
        },
      },
    } as unknown as NonNullable<Schema<"FitResponse">["diagnostics"]>,
  });
  const log = fitLog({
    mode: modeOf("dpb_s_rho"),
    scattering: "acPh",
    fit: result,
    startNet: null,
  });
  expect(log.map(({ title }) => title).slice(1, 3)).toEqual([
    "Band 1 far away",
    "Grid of 30 band 1 layouts",
  ]);
  expect(log[2]?.text).toContain("E₂ − E₁ and m₂/m₁ held at each");
  expect(log[3]?.text).toBe("Band 1 not needed: it does not lower χ² enough");
});

test("a nested TPB fit logs both far bands, the grids and which bands it kept", () => {
  const nested = (kept: number[], settled = true, searched = [2, 3]) =>
    done({
      algorithm: "fit-engine-v1",
      iterations: null,
      diagnostics: {
        engine: {
          ...ENGINE,
          errors: { seebeck: 0.05, resistivity: 0.05, hall: 0.1 },
          nested: {
            points: 180,
            refined: 6,
            band_2_kept: kept.length > 0,
            bands_kept: kept,
            bands: 3,
            bands_searched: searched,
            settled,
            chi2_far: 1200,
            chi2_chosen: 570,
            chi2_threshold: 250,
            searched: {},
            window: {},
            window_open: {},
            elapsed_s: 79,
          },
        },
      } as unknown as NonNullable<Schema<"FitResponse">["diagnostics"]>,
    });
  // The log keys on the grid summary, not on the mode's parameters.
  const one = fitLog({
    mode: modeOf("dpb_s_rho_rh"),
    scattering: "acPh",
    fit: nested([3]),
    startNet: null,
  });
  expect(one.slice(1, 3).map(({ title }) => title)).toEqual([
    "Bands 2 and 3 far away",
    "Grids of 180 band layouts",
  ]);
  expect(one[4]?.text).toBe("Band 3 kept; band 2 not needed");
  const both = fitLog({
    mode: modeOf("dpb_s_rho_rh"),
    scattering: "acPh",
    fit: nested([2, 3]),
    startNet: null,
  });
  expect(both[4]?.text).toBe("Bands 2 and 3 lower χ² enough to be kept");
  const moved = fitLog({
    mode: modeOf("dpb_s_rho_rh"),
    scattering: "acPh",
    fit: nested([2, 3], false),
    startNet: null,
  });
  expect(moved[4]?.text).toBe(
    "Bands 2 and 3 kept, but they moved each other between grids: their places are not settled",
  );
  const none = fitLog({
    mode: modeOf("dpb_s_rho_rh"),
    scattering: "acPh",
    fit: nested([]),
    startNet: null,
  });
  expect(none[4]?.text).toBe("Bands 2 and 3 not needed: one band is enough");
  // When the majority-type band is band 2, bands 1 and 3 are the ones placed on the grids.
  const anchored = fitLog({
    mode: modeOf("dpb_s_rho_rh"),
    scattering: "acPh",
    fit: nested([3], true, [1, 3]),
    startNet: null,
  });
  expect(anchored[1]?.title).toBe("Bands 1 and 3 far away");
  expect(anchored[4]?.text).toBe("Band 3 kept; band 1 not needed");
});
