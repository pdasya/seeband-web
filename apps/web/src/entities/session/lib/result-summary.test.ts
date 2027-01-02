// @vitest-environment node
import { describe, expect, test } from "vitest";

import { MODELS, SYNTHETIC_SEEBECK_ISSUE } from "@e2e/support/models";
import type { SessionData } from "@entities/measurement/@x/session";
import type { Schema } from "@shared/api";

import { SESSION_STRINGS } from "../config/strings";
import type { FitState } from "../model/store";
import {
  fitEndNote,
  fitIterations,
  hasFittedValues,
  parameterRows,
  quantityMark,
  resultIssues,
  resultRows,
  rmseSymbol,
} from "./result-summary";

const models = MODELS.models as Schema<"ModelResponse">[];
const allModes = models.flatMap(({ fit_modes: modes }) => modes);
const modelOf = (id: string) =>
  models.find((model) => model.id === id) as Schema<"ModelResponse">;
const modeOf = (id: string) =>
  allModes.find((mode) => mode.id === id) as Schema<"FitModeResponse">;

const RESULT: Schema<"FitResponse"> = {
  parameters: {},
  status: "converged",
  iterations: 4,
  parameter_errors: {},
  parameter_status: {},
  at_bounds: [],
  known_issues: [],
  held: [],
};
const done = (result: Partial<Schema<"FitResponse">>) =>
  ({ status: "done", result: { ...RESULT, ...result } }) as const;
const NO_FLAGS = { fit: [], measured: [], derived: [] };
// What the server says of each fitted parameter of the DPB modes here.
const ESTIMATED: Schema<"FitResponse">["parameter_status"] = {
  m_eff: "estimated",
  band_gap: "estimated",
  mu_300_k: "estimated",
  A: "estimated",
  B: "estimated",
  F: "estimated",
  G: "estimated",
};
// And of m₁, which only S + ρ + R_H fits.
const WITH_M1: Schema<"FitResponse">["parameter_status"] = {
  ...ESTIMATED,
  m1: "estimated",
};

describe("rmseSymbol", () => {
  const entry = (loadedAs: "resistivity" | "conductivity") =>
    ({ measurement: { loaded_as: loadedAs } }) as unknown as SessionData;

  test("is ρ = 1/σ where ρ came from a σ file, as the RMSE compares with 1/σ", () => {
    expect(
      rmseSymbol("resistivity", { resistivity: entry("conductivity") }),
    ).toBe("ρ = 1/σ");
    expect(
      rmseSymbol("resistivity", { resistivity: entry("resistivity") }),
    ).toBe("ρ");
    expect(rmseSymbol("seebeck", {})).toBe("S");
  });
});

describe("fitIterations", () => {
  test("comes from the state a fit is in", () => {
    expect(fitIterations({ status: "idle" })).toBeNull();
    expect(fitIterations({ status: "waiting" })).toBeNull();
    expect(
      fitIterations({ status: "running", iteration: 2, lastParameters: null }),
    ).toBe(2);
    expect(
      fitIterations({ status: "stopped", iteration: 3, lastParameters: null }),
    ).toBe(3);
    expect(fitIterations(done({}))).toBe(4);
    expect(fitIterations(done({ iterations: null }))).toBeNull();
  });
});

const LIMIT_20 = { ...modeOf("dpb_s_rho"), max_iterations: 20 };

describe("fitEndNote", () => {
  test("says nothing of a fit that converged, or has not ended", () => {
    expect(fitEndNote(done({}), LIMIT_20)).toBeNull();
    expect(fitEndNote({ status: "idle" }, LIMIT_20)).toBeNull();
    expect(
      fitEndNote(
        { status: "running", iteration: 1, lastParameters: null },
        LIMIT_20,
      ),
    ).toBeNull();
  });

  test("names the limit, if it is known", () => {
    expect(fitEndNote(done({ status: "iteration_limit" }), LIMIT_20)).toContain(
      "limit of 20 iterations",
    );
    expect(fitEndNote(done({ status: "iteration_limit" }), null)).toContain(
      "its iteration limit",
    );
  });

  test("tells last values from start values", () => {
    expect(
      fitEndNote(
        { status: "stopped", iteration: null, lastParameters: null },
        LIMIT_20,
      ),
    ).toContain("the values it started from");
    expect(
      fitEndNote(
        { status: "stopped", iteration: 1, lastParameters: { A: 1 } },
        LIMIT_20,
      ),
    ).toContain("its last values");
    expect(
      fitEndNote(
        { status: "stopped", iteration: 3, lastParameters: { A: 1 }, kept: 1 },
        LIMIT_20,
      ),
    ).toContain("the lowest χ² so far in the stage it was in");
    expect(fitEndNote(done({ status: "stopped" }), LIMIT_20)).toContain(
      "its last values",
    );
  });

  test("a stop during the range check leaves a finished fit", () => {
    expect(
      fitEndNote(
        {
          status: "stopped",
          iteration: 57,
          lastParameters: { A: 1 },
          lastStart: "range 12 0.150 eV x 0.25",
        },
        LIMIT_20,
      ),
    ).toContain("The values are a finished fit");
  });

  test("a failure of either kind is no fitted result", () => {
    const text =
      "The fit failed, so these are not a fitted result: they are its start values or those of its last iteration.";
    expect(fitEndNote(done({ status: "failed" }), LIMIT_20)).toBe(text);
    expect(
      fitEndNote(
        {
          status: "failed",
          failure: { code: "x", message: "x", details: [] },
        },
        LIMIT_20,
      ),
    ).toBe(text);
  });
});

describe("parameterRows", () => {
  test("shows the scattering's parameters, saved or default", () => {
    const rows = parameterRows({
      mode: modeOf("dpb_s_rho"),
      scattering: "dis",
      saved: { band_gap: 554 },
      fit: { status: "idle" },
    });
    const names = rows.map(({ name }) => name);
    expect(names).toContain("F");
    expect(names).not.toContain("A");
    expect(rows.find(({ name }) => name === "band_gap")).toMatchObject({
      symbol: "E_g",
      value: "0,048 eV",
      bounds: "-1,034 … 1,034",
      atBound: false,
    });
  });

  test("converts values and bounds to what the user sees", () => {
    const row = parameterRows({
      mode: modeOf("spb_s"),
      scattering: "ionized",
      saved: { mu_300_k: 1000 },
      fit: { status: "idle" },
    }).find(({ name }) => name === "mu_300_k");
    expect(row).toMatchObject({ value: "0,086 eV", bounds: "-0,259 … 0,259" });
  });

  test("shows bounds of the user's in place of the description's", () => {
    const rows = parameterRows({
      mode: modeOf("dpb_s_rho"),
      scattering: "acPh",
      saved: undefined,
      fit: { status: "idle" },
      custom: { band_gap: { lower: 500, upper: 1500 } },
    });
    expect(rows.find(({ name }) => name === "band_gap")?.bounds).toBe(
      "0,043 … 0,129",
    );
    expect(rows.find(({ name }) => name === "mu_300_k")?.bounds).toBe(
      "-0,3 … 0,3",
    );
  });

  test("a value with no fit bounds says it is not fitted", () => {
    const row = parameterRows({
      mode: modeOf("spb_s"),
      scattering: null,
      saved: undefined,
      fit: {
        status: "idle",
      },
    }).find(({ name }) => name === "band_mass");
    expect(row?.bounds).toBe("not fitted");
    expect(row?.value).toMatch(/ mₑ$/);
  });

  test("gives the slope of Δ the fit ran with, and the entered one where its result has none", () => {
    const slopeShown = (fit: FitState) =>
      parameterRows({
        mode: modeOf("dpb_s"),
        scattering: "acPh",
        saved: undefined,
        fit,
        selection: {
          model: "dpb",
          parameterization: "explicit_potential_v1",
          bandOffsetSlopeEvPerK: -2e-4,
        },
      }).find(({ symbol }) => symbol === "dΔ/dT")?.value;
    const ran = (slope: number) =>
      done({ accepted: { bounds: {}, band_offset_slope_ev_per_k: slope } });

    expect(slopeShown(ran(3e-4))).toBe("3 × 10⁻⁴ eV/K");
    expect(slopeShown(ran(0))).toBeUndefined();
    expect(slopeShown(done({}))).toBe("-2 × 10⁻⁴ eV/K");
  });

  test("marks a bound only on a result that fitted something", () => {
    const at = (fit: Parameters<typeof parameterRows>[0]["fit"]) =>
      parameterRows({
        mode: modeOf("dpb_s_rho"),
        scattering: "acPh",
        saved: undefined,
        fit,
      })
        .filter(({ atBound }) => atBound)
        .map(({ name }) => name);
    expect(at(done({ at_bounds: ["band_gap"] }))).toEqual(["band_gap"]);
    expect(
      at(done({ status: "iteration_limit", at_bounds: ["band_gap"] })),
    ).toEqual(["band_gap"]);
    expect(at(done({ status: "failed", at_bounds: ["band_gap"] }))).toEqual([]);
    expect(at({ status: "idle" })).toEqual([]);
  });
});

describe("resultIssues", () => {
  const original = modeOf("dpb_s_rho_rh");
  const mode = {
    ...original,
    known_issues: [
      ...original.known_issues,
      SYNTHETIC_SEEBECK_ISSUE,
      { ...SYNTHETIC_SEEBECK_ISSUE, id: "fit_only", curve_kinds: [] },
    ],
  };

  test("every known error of every mode has its own text", () => {
    const known: Record<string, string> = SESSION_STRINGS.fit.knownIssueTexts;
    for (const { known_issues: issues } of allModes) {
      for (const { message_key: key } of issues) {
        expect(known[key], key).toBeDefined();
      }
    }
  });

  test("texts name no ids", () => {
    for (const text of Object.values(SESSION_STRINGS.fit.knownIssueTexts)) {
      expect(text).not.toMatch(/[a-z]+_[a-z]+/);
    }
  });

  test("one from several sources comes once, with no flags none", () => {
    expect(resultIssues(mode, NO_FLAGS)).toEqual([]);
    expect(
      resultIssues(mode, {
        fit: [SYNTHETIC_SEEBECK_ISSUE.id],
        measured: [SYNTHETIC_SEEBECK_ISSUE.id],
        derived: [SYNTHETIC_SEEBECK_ISSUE.id],
      }),
    ).toHaveLength(1);
  });

  test("goes to the quantity its column names", () => {
    const [issue] = resultIssues(mode, {
      ...NO_FLAGS,
      measured: [SYNTHETIC_SEEBECK_ISSUE.id],
    });
    expect(issue).toMatchObject({
      quantities: ["seebeck"],
      place: "curves",
      severity: "unreliable",
    });
  });

  test("goes to every quantity when it names no column", () => {
    const withoutColumns = {
      ...mode,
      known_issues: mode.known_issues.map((issue) =>
        issue.id === SYNTHETIC_SEEBECK_ISSUE.id
          ? { ...issue, columns: [] }
          : issue,
      ),
    };
    const [issue] = resultIssues(withoutColumns, {
      ...NO_FLAGS,
      measured: [SYNTHETIC_SEEBECK_ISSUE.id],
    });
    expect(issue?.quantities).toEqual(["seebeck", "resistivity", "hall"]);
    expect(issue?.severity).toBe("unreliable");
  });

  test("a fit's flag marks the curves drawn from its values too", () => {
    const [issue] = resultIssues(mode, {
      ...NO_FLAGS,
      fit: [SYNTHETIC_SEEBECK_ISSUE.id],
    });
    expect(issue?.quantities).toEqual(["seebeck"]);
    expect(issue?.place).toBe("curves");
  });

  test("with no measured curve, a fit's flag goes with the fitted values", () => {
    const [issue] = resultIssues(mode, {
      ...NO_FLAGS,
      fit: ["fit_only"],
    });
    expect(issue?.quantities).toEqual([]);
    expect(issue?.place).toBe("fit");
  });

  test("the curves of the open tab mark no RMSE", () => {
    const [issue] = resultIssues(mode, {
      ...NO_FLAGS,
      derived: [SYNTHETIC_SEEBECK_ISSUE.id],
    });
    expect(issue?.quantities).toEqual([]);
    expect(issue?.place).toBe("curves");
  });

  test("an id not in the description still shows, as unreliable", () => {
    const [issue] = resultIssues(undefined, {
      ...NO_FLAGS,
      measured: ["new_one"],
    });
    expect(issue).toMatchObject({
      text: SESSION_STRINGS.fit.knownIssueOther,
      severity: "unreliable",
      quantities: [],
    });
  });
});

describe("quantityMark", () => {
  const issue = (severity: "unreliable" | "caution") =>
    ({
      id: severity,
      text: "",
      severity,
      quantities: ["seebeck"],
      place: "curves",
    }) as const;

  test("gives the worst on that quantity", () => {
    expect(quantityMark([], "seebeck")).toBeNull();
    expect(quantityMark([issue("caution")], "hall")).toBeNull();
    expect(quantityMark([issue("caution")], "seebeck")).toBe("caution");
    expect(
      quantityMark([issue("caution"), issue("unreliable")], "seebeck"),
    ).toBe("unreliable");
  });
});

describe("hasFittedValues", () => {
  test("only a fit that gave values", () => {
    expect(hasFittedValues(done({}))).toBe(true);
    expect(hasFittedValues(done({ status: "iteration_limit" }))).toBe(true);
    expect(hasFittedValues(done({ status: "failed" }))).toBe(false);
    expect(
      hasFittedValues({
        status: "stopped",
        iteration: 2,
        lastParameters: { band_gap: 900 },
      }),
    ).toBe(true);
    expect(
      hasFittedValues({
        status: "stopped",
        iteration: null,
        lastParameters: null,
      }),
    ).toBe(false);
    expect(hasFittedValues({ status: "idle" })).toBe(false);
    expect(
      hasFittedValues({
        status: "running",
        iteration: 1,
        lastParameters: null,
      }),
    ).toBe(false);
  });
});

describe("resultRows", () => {
  const selection = (scattering: string | null, model = "dpb") => ({
    model,
    scattering,
    band1Degeneracy: 2,
    band2Degeneracy: 1,
  });
  const rowsOf = (model: string, mode: string, scattering: string | null) =>
    resultRows({
      model: modelOf(model),
      mode: modeOf(mode),
      selection: selection(scattering, model),
      saved: undefined,
      fit: done({ parameter_status: ESTIMATED }),
    });
  const statuses = (rows: ReturnType<typeof rowsOf>) =>
    Object.fromEntries(
      rows.map(({ name, status }) => [
        name,
        status.kind === "needs"
          ? `needs ${status.quantities.join(",")}`
          : status.kind === "found"
            ? status.status
            : status.kind,
      ]),
    );

  test("a result with m₁ shows the DOS mass of all N₁ valleys, derived, after the parameters", () => {
    const fit = done({
      parameter_status: WITH_M1,
      parameters: { ...RESULT.parameters, m1: 0.5 },
      derived: { dos_mass_1_me: 0.7937005259840998 },
    });
    const rows = resultRows({
      model: modelOf("dpb"),
      mode: modeOf("dpb_s_rho_rh"),
      selection: selection("acPh"),
      saved: undefined,
      fit,
    });
    const dos = rows.find(({ name }) => name === "dos_mass_1");
    expect(dos).toMatchObject({
      symbol: "m_DOS",
      value: "0,7937005259840998 mₑ",
      bounds: "",
      status: { kind: "derived" },
    });
    expect(dos?.meaning).toMatch(
      /^DOS mass of all 2 equivalent valleys of band 1/,
    );
    // With one valley it is m₁ itself, and without a derived value there is nothing to show.
    expect(
      resultRows({
        model: modelOf("dpb"),
        mode: modeOf("dpb_s_rho_rh"),
        selection: { ...selection("acPh"), band1Degeneracy: 1 },
        saved: undefined,
        fit,
      }).some(({ name }) => name === "dos_mass_1"),
    ).toBe(false);
    expect(
      rowsOf("dpb", "dpb_s_rho_rh", "acPh").some(
        ({ name }) => name === "dos_mass_1",
      ),
    ).toBe(false);
  });

  test("no DOS mass from an m₁ that the fit did not find", () => {
    const derived = { dos_mass_1_me: 0.7937005259840998 };
    const parameters = { ...RESULT.parameters, m1: 0.5 };
    const hasDosMass = (fitMode: string, fit: FitState, held: string[] = []) =>
      resultRows({
        model: modelOf("dpb"),
        mode: modeOf(fitMode),
        selection: selection("acPh"),
        saved: undefined,
        fit,
        custom: undefined,
        held,
      }).some(({ name }) => name === "dos_mass_1");
    // A failed fit leaves its start values.
    expect(
      hasDosMass(
        "dpb_s_rho_rh",
        done({
          status: "failed",
          parameter_status: WITH_M1,
          parameters,
          derived,
        }),
      ),
    ).toBe(false);
    // In S + ρ m₁ is the value entered: only R_H finds it.
    expect(
      hasDosMass(
        "dpb_s_rho",
        done({ parameter_status: WITH_M1, parameters, derived }),
      ),
    ).toBe(false);
    // Held by the user, or not determined by the data.
    expect(
      hasDosMass(
        "dpb_s_rho_rh",
        done({ parameter_status: WITH_M1, parameters, derived }),
        ["m1"],
      ),
    ).toBe(false);
    expect(
      hasDosMass(
        "dpb_s_rho_rh",
        done({
          parameter_status: { ...WITH_M1, m1: "not_determined" },
          parameters,
          derived,
        }),
      ),
    ).toBe(false);
    // At its bound, the bound set it.
    expect(
      hasDosMass(
        "dpb_s_rho_rh",
        done({
          parameter_status: { ...WITH_M1, m1: "at_bound" },
          parameters,
          derived,
        }),
      ),
    ).toBe(false);
  });

  test("DPB S + ρ: fitted values, fixed degeneracies, and m₁ needs R_H", () => {
    const rows = rowsOf("dpb", "dpb_s_rho", "acPh");
    expect(statuses(rows)).toEqual({
      m_eff: "estimated",
      band_gap: "estimated",
      mu_300_k: "estimated",
      A: "estimated",
      B: "estimated",
      degeneracy: "fixed",
      m1: "needs hall",
    });
    expect(rows.find(({ name }) => name === "degeneracy")).toMatchObject({
      symbol: "N₁, N₂",
      value: "2, 1",
      bounds: "",
    });
    expect(rows.find(({ name }) => name === "m1")).toMatchObject({
      symbol: "m₁",
      value: "",
      bounds: "",
    });
    expect(rows.find(({ name }) => name === "band_gap")?.meaning).not.toBe("");
  });

  test("after a fit, the bounds are those it ran within, not the description's", () => {
    const rows = resultRows({
      model: modelOf("dpb"),
      mode: modeOf("dpb_s_rho"),
      selection: selection("acPh"),
      saved: undefined,
      fit: done({
        parameter_status: ESTIMATED,
        accepted: { bounds: { band_gap: { lower: 500, upper: 1500 } } },
      } as Partial<Schema<"FitResponse">>),
    });
    const before = resultRows({
      model: modelOf("dpb"),
      mode: modeOf("dpb_s_rho"),
      selection: selection("acPh"),
      saved: undefined,
      fit: { status: "idle" },
    });
    const gap = (from: typeof rows) =>
      from.find(({ name }) => name === "band_gap")?.bounds;
    expect(gap(rows)).not.toBe(gap(before));
    // 500 and 1500 K in eV, to 1 meV.
    expect(gap(rows)).toMatch(/^0,043 … 0,129$/);
  });

  test("a parameter held at its value says so, with no bounds", () => {
    const rows = resultRows({
      model: modelOf("dpb"),
      mode: modeOf("dpb_s_rho"),
      selection: selection("acPh"),
      saved: undefined,
      fit: done({ parameter_status: ESTIMATED }),
      custom: undefined,
      held: ["band_gap"],
    });
    expect(statuses(rows)).toMatchObject({
      band_gap: "held",
      m_eff: "estimated",
    });
    expect(rows.find(({ name }) => name === "band_gap")?.bounds).toBe("");
  });

  test("DPB S: what needs ρ or R_H, and nothing that depends on a scattering", () => {
    expect(statuses(rowsOf("dpb", "dpb_s", null))).toEqual({
      m_eff: "estimated",
      band_gap: "estimated",
      mu_300_k: "estimated",
      degeneracy: "fixed",
      m1: "needs resistivity,hall",
    });
  });

  test("the scattering in use decides what another mode would add", () => {
    expect(statuses(rowsOf("dpb", "dpb_s_rho", "dis")).m1).toBe("needs hall");
    expect(statuses(rowsOf("dpb", "dpb_s_rho", "dis")).F).toBe("estimated");
  });

  test("each status the server gives is shown as given, and none is green", () => {
    const rows = resultRows({
      model: modelOf("dpb"),
      mode: modeOf("dpb_s_rho"),
      selection: selection("acPh"),
      saved: undefined,
      fit: done({
        parameter_status: {
          m_eff: "at_bound",
          band_gap: "did_not_move",
          mu_300_k: "not_determined",
          A: "estimated",
        },
      }),
    });
    expect(statuses(rows)).toMatchObject({
      m_eff: "at_bound",
      band_gap: "did_not_move",
      mu_300_k: "not_determined",
      A: "estimated",
      // One the server left out is not assessed, rather than taken for estimated.
      B: "not_assessed",
    });
  });

  test("a fit stopped here assesses nothing, and with no fit nothing is fitted", () => {
    const of = (fit: FitState) =>
      statuses(
        resultRows({
          model: modelOf("dpb"),
          mode: modeOf("dpb_s"),
          selection: selection(null),
          saved: undefined,
          fit,
        }),
      );
    expect(
      of({ status: "stopped", iteration: 2, lastParameters: { m_eff: 1 } })
        .m_eff,
    ).toBe("not_assessed");
    expect(of({ status: "idle" }).m_eff).toBe("free");
    expect(
      of({
        status: "failed",
        failure: { code: "x", message: "m", details: [] },
      }).m_eff,
    ).toBe("free");
  });

  test("names the fewest data that find a parameter, in any order of modes", () => {
    const dpb = modelOf("dpb");
    // Backwards, so that the mode with R_H comes first, and with a scattering, so that A counts.
    const reversed = { ...dpb, fit_modes: [...dpb.fit_modes].reverse() };
    const rows = resultRows({
      model: reversed,
      mode: modeOf("dpb_s"),
      selection: selection("acPh"),
      saved: undefined,
      fit: done({}),
    });
    expect(statuses(rows)).toMatchObject({
      A: "needs resistivity",
      B: "needs resistivity",
      m1: "needs resistivity,hall",
    });
    expect(statuses(rows)).not.toHaveProperty("C");
  });

  test("a mode that cannot run makes nothing needed", () => {
    const dpb = modelOf("dpb");
    const withoutHall = {
      ...dpb,
      fit_modes: dpb.fit_modes.map((mode) =>
        mode.id === "dpb_s_rho_rh" ? { ...mode, disabled: true } : mode,
      ),
    };
    const rows = resultRows({
      model: withoutHall,
      mode: modeOf("dpb_s_rho"),
      selection: selection("acPh"),
      saved: undefined,
      fit: done({}),
    });
    expect(statuses(rows)).not.toHaveProperty("m1");
  });

  test("with all data, nothing is needed", () => {
    const rows = rowsOf("dpb", "dpb_s_rho_rh", "acPh");
    expect(rows.filter(({ status }) => status.kind === "needs")).toEqual([]);
  });

  test("SPB: a mass the mode does not fit is fixed, with no bounds", () => {
    const rows = rowsOf("spb", "spb_s_rho", "acPh");
    expect(rows.find(({ name }) => name === "band_mass")).toMatchObject({
      status: { kind: "fixed" },
      bounds: "",
    });
    expect(rows.some(({ name }) => name === "degeneracy")).toBe(false);
    expect(rows.filter(({ status }) => status.kind === "needs")).toEqual([]);
  });
});

test("virgin Fermi result rows show the default start without rewriting custom bounds", () => {
  const rows = parameterRows({
    mode: modeOf("dpb_s_rho"),
    scattering: "acPh",
    saved: undefined,
    fit: { status: "idle" },
    custom: { mu_300_k: { lower: -500, upper: 2000 } },
    held: [],
    selection: {
      parameterization: "explicit_potential_v1",
      bandConfiguration: "vb_cb",
    },
  });
  expect(rows.find(({ name }) => name === "mu_300_k")).toMatchObject({
    value: "-0,009 eV",
    bounds: "-0,043 … 0,172",
  });
});
