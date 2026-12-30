import assert from "node:assert/strict";

// @vitest-environment node
import { describe, expect, test } from "vitest";

import { MODELS } from "@e2e/support/models";
import {
  createSessionStore,
  type FitState,
  type SessionState,
} from "@entities/session";
import type { Schema } from "@shared/api";

import {
  commented,
  csvField,
  csvFile,
  dataFile,
  derivedColumns,
  derivedRows,
  type ExportContext,
  exportHeader,
  exportShortHeader,
  graphFile,
  numberText,
  parametersCsv,
  parametersFile,
  shortCsvFile,
  shortDataFile,
  table,
  zipEntries,
} from "./export-files";

const modes = (MODELS.models as Schema<"ModelResponse">[]).flatMap(
  ({ fit_modes: fitModes }) => fitModes,
);
const modeOf = (id: string) =>
  modes.find((mode) => mode.id === id) as Schema<"FitModeResponse">;

const RESULT: Schema<"FitResponse"> = {
  parameters: {},
  status: "converged",
  iterations: 2,
  parameter_errors: {},
  parameter_status: {},
  at_bounds: [],
  known_issues: [],
  held: [],
};
const DONE: FitState = { status: "done", result: RESULT };
const AT_BOUND: Schema<"FitResponse"> = {
  ...RESULT,
  at_bounds: ["band_gap"],
  parameter_status: { band_gap: "at_bound", mu_300_k: "not_determined" },
};
const SELECTION = {
  model: "dpb",
  fitMode: "dpb_s_rho",
  scattering: "acPh",
  band1Degeneracy: 1,
  band2Degeneracy: 2,
  minTemperatureK: 50,
  maxTemperatureK: 800,
};
const CONTEXT: ExportContext = {
  appVersion: "1.2.3",
  apiVersion: "0.4.0",
  date: "2026-11-08T12:00:00.000Z",
  modelId: "dpb",
  modeLabel: "S + ρ",
  selection: SELECTION,
  degeneracy: true,
  fit: DONE,
  demo: false,
  issues: [],
};

describe("numbers and tables", () => {
  test("numbers keep a point and full precision, and leave out what is not finite", () => {
    expect(numberText(0.1 + 0.2)).toBe("0.30000000000000004");
    expect(numberText(-1.5e-7)).toBe("-1.5e-7");
    expect(numberText(null)).toBe("");
    expect(numberText(Number.NaN)).toBe("");
  });

  test("columns of other lengths leave empty fields, as the desktop's do", () => {
    expect(
      table([
        { legend: "a", values: [1, 2, 3] },
        { legend: "b", values: [4] },
        { legend: "c", values: [5, null] },
      ]),
    ).toBe("a\tb\tc\n1\t4\t5\n2\t\t\n3\t\t\n");
  });

  test("a header is comments, and no header is nothing", () => {
    expect(commented(["one", "two"])).toBe("# one\n# two\n");
    expect(commented([])).toBe("");
  });
});

describe("the header", () => {
  test("says what the file is of", () => {
    expect(exportHeader(CONTEXT)).toEqual([
      "SeeBand Web 1.2.3, API 0.4.0 when exported",
      "Export server core unknown",
      "Fit core unknown",
      "Exported 2026-11-08T12:00:00.000Z",
      "Model DPB, fit mode S + ρ",
      "Scattering acPh",
      "Fit range 50-800 K",
      "Band degeneracies N1 = 1, N2 = 2",
      "Fit converged, 2 iterations",
      "Fitting method: Unknown",
    ]);
  });

  test("keeps fit provenance distinct from the current export server", () => {
    const lines = exportHeader({
      ...CONTEXT,
      serverCoreVersion: "0.1.0",
      curveCoreVersions: ["0.1.0"],
      fit: { status: "done", result: { ...RESULT, core_version: "0.0.0" } },
    });
    expect(lines).toContain("Export server core 0.1.0");
    expect(lines).toContain("Fit core 0.0.0");
    expect(lines).toContain("Curve core 0.1.0");
  });

  test("does not attribute legacy results to the current core", () => {
    const lines = exportHeader({ ...CONTEXT, serverCoreVersion: "0.1.0" });
    expect(lines).toContain("Fit core unknown");
    expect(lines).not.toContain("Fit core 0.1.0");
  });

  test("says where ρ is 1/σ of a σ file", () => {
    const lines = exportHeader({ ...CONTEXT, fromConductivity: true });
    expect(lines).toContain(
      "rho is 1/sigma of the loaded conductivity data, so its RMSE compares the fit with 1/sigma",
    );
    expect(exportHeader(CONTEXT).join("\n")).not.toContain("1/sigma");
  });

  test("names the range a fit used where the data narrowed the interpolation", () => {
    const lines = exportHeader({
      ...CONTEXT,
      limitedRanges: [{ quantity: "seebeck", minK: 50, maxK: 750 }],
    });
    expect(lines).toContain("Fit range 50-800 K");
    expect(lines).toContain(
      "Interpolated S only over 50-750 K, where its data end",
    );
  });

  test("demo data, known issues, no fit, no scattering and one band", () => {
    const lines = exportHeader({
      ...CONTEXT,
      apiVersion: null,
      demo: true,
      degeneracy: false,
      selection: { ...SELECTION, scattering: null },
      fit: { status: "idle" },
      issues: [
        {
          id: "no_chemical_potential",
          text: "The Fermi energy is outside the band.",
          severity: "unreliable",
          quantities: ["hall"],
          place: "curves",
        },
      ],
    });
    expect(lines[0]).toBe("SeeBand Web 1.2.3");
    expect(lines).toContain(
      "Demo data: synthetic, made with the DPB model and noise. Not a measurement.",
    );
    expect(lines.some((line) => line.startsWith("Scattering"))).toBe(false);
    expect(lines.some((line) => line.startsWith("Band degeneracies"))).toBe(
      false,
    );
    expect(lines).toContain("No fit: the values are those on the screen");
    expect(lines.at(-1)).toBe(
      "Unreliable: The Fermi energy is outside the band. (no_chemical_potential)",
    );
  });

  test("a fit under way or failed says so, as no fitted curve goes with it", () => {
    expect(exportHeader({ ...CONTEXT, fit: { status: "waiting" } })).toContain(
      "A fit is running: no fitted curve yet",
    );
    expect(
      exportHeader({
        ...CONTEXT,
        fit: { status: "running", iteration: 3, lastParameters: {} },
      }),
    ).toContain("A fit is running, at iteration 3: no fitted curve yet");
    expect(
      exportHeader({
        ...CONTEXT,
        fit: {
          status: "failed",
          failure: { code: "fit_failed", message: "x", details: [] },
        },
      }),
    ).toContain("The fit failed: no fitted curve");
  });

  test("a stopped fit says after which iteration", () => {
    expect(
      exportHeader({
        ...CONTEXT,
        fit: { status: "stopped", iteration: 4, lastParameters: {} },
      }),
    ).toContain("Fit stopped, 4 iterations");
  });
});

const curves = (
  values: Record<string, number[]>,
  temperatureK = [100, 200],
): Schema<"CalcResponse"> => ({
  temperature_k: temperatureK,
  curves: values,
  known_issues: [],
  rmse: {},
});

describe("the data file", () => {
  const session: Pick<SessionState, "data" | "interpolation"> = {
    data: {
      seebeck: {
        measurement: {
          temperature_k: [100, 150, 200],
          values: [1e-4, 1.5e-4, 2e-4],
          points: 3,
          min_temperature_k: 100,
          max_temperature_k: 200,
          loaded_as: "seebeck",
        },
        source: { kind: "file", name: "s.txt" },
        extrapolated: false,
        text: "",
      },
    },
    interpolation: {
      enabled: false,
      loading: false,
      values: {},
      failed: [],
      failure: null,
    },
  };

  test("has each quantity's data and curves, before and after the fit, in SI", () => {
    const file = dataFile({
      header: ["head"],
      mode: modeOf("dpb_s_rho"),
      session,
      preFit: curves({ seebeck_v_per_k: [1, 2], resistivity_ohm_m: [3, 4] }),
      fitted: curves({ seebeck_v_per_k: [5, 6], resistivity_ohm_m: [7, 8] }),
    });
    const [comment, legends, ...rows] = file.split("\n").slice(0, -1);
    expect(comment).toBe("# head");
    expect(legends?.split("\t")).toEqual([
      "Temperature [K]",
      "Experimental Seebeck coefficient [V/K]",
      "Temperature [K]",
      "Pre-fit Seebeck coefficient [V/K]",
      "Temperature [K]",
      "Fit Seebeck coefficient [V/K]",
      "Temperature [K]",
      "Pre-fit electrical resistivity [Ohm*m]",
      "Temperature [K]",
      "Fit electrical resistivity [Ohm*m]",
    ]);
    expect(rows).toEqual([
      "100\t0.0001\t100\t1\t100\t5\t100\t3\t100\t7",
      "150\t0.00015\t200\t2\t200\t6\t200\t4\t200\t8",
      "200\t0.0002\t\t\t\t\t\t\t\t",
    ]);
  });

  test("with no fit, the curve of the values on the screen is the one before a fit", () => {
    const legends = dataFile({
      header: [],
      mode: modeOf("dpb_s"),
      session,
      preFit: curves({ seebeck_v_per_k: [1, 2] }),
      fitted: null,
    }).split("\n")[0];
    expect(legends).not.toMatch(/Fit Seebeck/);
    expect(legends).toMatch(/Pre-fit Seebeck/);
  });

  test("interpolated values on their way for another range stay out", () => {
    const legends = dataFile({
      header: [],
      mode: modeOf("dpb_s"),
      session: {
        ...session,
        interpolation: {
          ...session.interpolation,
          enabled: true,
          loading: true,
          values: {
            seebeck: {
              temperature_k: [100],
              values: [1e-4],
              extrapolated: false,
              range_limited: false,
              measured_points_in_range: 1,
              underdetermined: false,
            },
          },
        },
      },
      preFit: null,
      fitted: null,
    }).split("\n")[0];
    expect(legends).not.toMatch(/Interpolated/);
  });

  test("interpolated values a fit used come after the measured ones", () => {
    const legends = dataFile({
      header: [],
      mode: modeOf("dpb_s"),
      session: {
        ...session,
        interpolation: {
          ...session.interpolation,
          enabled: true,
          values: {
            seebeck: {
              temperature_k: [100, 120],
              values: [1e-4, 1.2e-4],
              extrapolated: false,
              range_limited: false,
              measured_points_in_range: 2,
              underdetermined: false,
            },
          },
        },
      },
      preFit: null,
      fitted: null,
    }).split("\n")[0];
    expect(legends?.split("\t")).toEqual([
      "Temperature [K]",
      "Experimental Seebeck coefficient [V/K]",
      "Temperature [K]",
      "Interpolated Seebeck coefficient [V/K]",
    ]);
  });
});

describe("the parameters file", () => {
  test("has each value as the screen shows it, with its unit and status", () => {
    const file = parametersFile({
      header: [],
      mode: modeOf("dpb_s_rho"),
      selection: SELECTION,
      saved: { band_gap: 900, mu_300_k: -50 },
      fit: { status: "done", result: AT_BOUND },
    });
    const lines = file.split("\n").slice(0, -1);
    // What no status says, above the values it qualifies.
    expect(lines[0]).toMatch(
      /^# The uncertainty of the values is not assessed\./,
    );
    expect(lines[1]).toBe("Parameter\tValue\tStatus");
    expect(lines).toContain(
      "E_g (position of band 2) [eV]\t0.07755599935930661\tat bound",
    );
    expect(lines.find((line) => line.startsWith("μ"))).toMatch(
      /\t-0\.004308666631072589\tnot determined by the data$/,
    );
    expect(lines.at(-1)).toBe("N1, N2 (band degeneracies)\t1, 2\tfixed");
  });

  test("a fit's μ at 0 K goes along as derived, in the text and the CSV", () => {
    const file = {
      header: [],
      mode: modeOf("dpb_s_rho"),
      selection: SELECTION,
      saved: undefined,
    };
    const fit: FitState = {
      status: "done",
      result: { ...RESULT, derived_mu_0_k: -50 },
    };
    expect(parametersFile({ ...file, fit }).split("\n")).toContain(
      "μ(0 K) (chemical potential at 0 K, derived from the fit) [eV]\t-0.004308666631072589\tderived, not fitted",
    );
    expect(parametersCsv({ ...file, fit })).toMatch(
      /^derived_mu_0_k,μ\(0 K\),.*,eV,-0\.004308666631072589,/m,
    );
    expect(parametersCsv({ ...file, fit: DONE })).not.toContain("derived_mu");
  });

  test("with no fit, a value the mode fits is not called fitted", () => {
    const lines = parametersFile({
      header: [],
      mode: modeOf("dpb_s_rho"),
      selection: SELECTION,
      saved: { band_gap: 900 },
      fit: { status: "idle" },
    }).split("\n");
    expect(lines).toContain(
      "E_g (position of band 2) [eV]\t0.07755599935930661\tnot fitted yet",
    );
    expect(lines.some((line) => line.endsWith("\tfitted"))).toBe(false);
  });

  test("after a failed fit, a value it fits says the fit failed, with no note", () => {
    const lines = parametersFile({
      header: [],
      mode: modeOf("dpb_s_rho"),
      selection: SELECTION,
      saved: { band_gap: 900 },
      fit: { status: "done", result: { ...RESULT, status: "failed" } },
    }).split("\n");
    expect(lines).toContain(
      "E_g (position of band 2) [eV]\t0.07755599935930661\tnot fitted: the fit failed",
    );
    expect(lines[0]).toBe("Parameter\tValue\tStatus");
  });

  test("a value the mode holds is fixed, and SPB has no degeneracies", () => {
    const lines = parametersFile({
      header: [],
      mode: modeOf("spb_s_rho"),
      selection: { ...SELECTION, scattering: "acPh" },
      saved: undefined,
      fit: DONE,
    }).split("\n");
    expect(lines.find((line) => line.startsWith("m"))).toMatch(/\tfixed$/);
    expect(lines.some((line) => line.startsWith("N1"))).toBe(false);
  });

  test("a value held in the fit says so, in the text and the CSV", () => {
    const fit: FitState = {
      status: "done",
      result: { ...RESULT, held: ["band_gap"] },
    };
    const lines = parametersFile({
      header: [],
      mode: modeOf("dpb_s_rho"),
      selection: SELECTION,
      saved: { band_gap: 900 },
      fit,
      held: ["band_gap"],
    }).split("\n");
    expect(lines).toContain(
      "E_g (position of band 2) [eV]\t0.07755599935930661\theld at its value",
    );
    expect(
      parametersCsv({
        header: [],
        mode: modeOf("dpb_s_rho"),
        selection: SELECTION,
        saved: { band_gap: 900 },
        fit,
        held: ["band_gap"],
      }),
    ).toMatch(/band_gap,.*,held at its value/);
  });
});

describe("a graph file", () => {
  test("names each column with its unit, and keeps a name it does not know", () => {
    expect(
      graphFile(
        [],
        [100, 200],
        [
          { name: "chemical_potential_k", values: [-10, 20] },
          { name: "some_new_curve_per_s", values: [1, 2] },
        ],
        { unit: "K", per_kelvin: 1 },
      ),
    ).toBe(
      "Temperature [K]\tChemical potential [K]\tsome_new_curve_per_s\n100\t-10\t1\n200\t20\t2\n",
    );
  });

  test("has an energy in the unit the screen shows, and leaves the rest", () => {
    expect(
      graphFile(
        [],
        [100, 200, 300],
        [
          { name: "chemical_potential_k", values: [-100, null, 2000] },
          { name: "electrical_conductivity_s_per_m", values: [1, 2, 3] },
        ],
        { unit: "eV", per_kelvin: 8.617333262e-5 },
      ),
    ).toBe(
      "Temperature [K]\tChemical potential [eV]\tElectrical conductivity [S/m]\n" +
        "100\t-0.008617333262\t1\n200\t\t2\n300\t0.17234666524\t3\n",
    );
  });
});

test("a graph file exports absolute L for total and bands in SI units only", () => {
  expect(
    graphFile(
      [],
      [100, 200],
      [
        { name: "lorenz_number_w_ohm_per_k2", values: [4.88e-8, null] },
        { name: "lorenz_number_band_1_w_ohm_per_k2", values: [2e-8, 2.1e-8] },
        { name: "lorenz_number_band_2_w_ohm_per_k2", values: [1.8e-8, 1.9e-8] },
      ],
      { unit: "K", per_kelvin: 1 },
    ),
  ).toBe(
    "Temperature [K]\tLorenz number L, without bipolar part [W*Ohm/K^2]\t" +
      "Lorenz number of band 1 [W*Ohm/K^2]\tLorenz number of band 2 [W*Ohm/K^2]\n" +
      "100\t4.88e-8\t2e-8\t1.8e-8\n200\t\t2.1e-8\t1.9e-8\n",
  );
});

describe("the other formats", () => {
  const session: Pick<SessionState, "data" | "interpolation"> = {
    data: {
      seebeck: {
        measurement: {
          temperature_k: [100, 150],
          values: [1e-4, 1.5e-4],
          points: 2,
          min_temperature_k: 100,
          max_temperature_k: 150,
          loaded_as: "seebeck",
        },
        source: { kind: "file", name: "s.txt" },
        extrapolated: false,
        text: "",
      },
    },
    interpolation: {
      enabled: false,
      loading: false,
      values: {},
      failed: [],
      failure: null,
    },
  };
  const preFit = curves({ seebeck_v_per_k: [1, 2], resistivity_ohm_m: [3, 4] });
  const fitted = curves({ seebeck_v_per_k: [5, 6], resistivity_ohm_m: [7, 8] });

  test("CSV has a row for each point, with its quantity, curve and unit", () => {
    const lines = csvFile({
      header: ["head"],
      mode: modeOf("dpb_s_rho"),
      session,
      preFit,
      fitted,
    })
      .split("\n")
      .slice(0, -1);
    expect(lines.slice(0, 4)).toEqual([
      "# head",
      "quantity,curve,temperature_k,value,unit",
      "seebeck,experimental,100,0.0001,V/K",
      "seebeck,experimental,150,0.00015,V/K",
    ]);
    expect(lines).toContain("seebeck,pre_fit,200,2,V/K");
    expect(lines).toContain("resistivity,fit,100,7,Ohm*m");
    expect(lines).toHaveLength(2 + 2 + 2 * 4);
  });

  test("a graph the ZIP lacks is named in its metadata", () => {
    const entries = zipEntries({
      header: ["head"],
      mode: modeOf("dpb_s"),
      session,
      preFit: null,
      fitted: null,
      parameters: "parameters",
      graphs: [],
      energy: { unit: "K", per_kelvin: 1 },
      missing: ["seebeck_by_band"],
    });
    expect(entries["metadata.txt"]).toBe(
      "head\nNot in this ZIP: graphs/seebeck_by_band.txt, as its curve could not be asked for\n",
    );
    expect(entries["graphs/seebeck_by_band.txt"]).toBeUndefined();
  });

  test("ZIP has a plain table for each part, with names the parser reads", () => {
    const entries = zipEntries({
      header: ["head"],
      mode: modeOf("dpb_s_rho"),
      session,
      preFit,
      fitted,
      parameters: "parameters",
      graphs: [
        {
          kind: "chemical_potential",
          result: curves({ chemical_potential_k: [1, 2] }),
        },
      ],
      energy: { unit: "eV", per_kelvin: 0.5 },
    });
    expect(Object.keys(entries).sort()).toEqual(
      [
        "metadata.txt",
        "parameters.txt",
        "data/seebeck.txt",
        "curves/pre-fit.txt",
        "curves/fit.txt",
        "graphs/chemical_potential.txt",
      ].sort(),
    );
    expect(entries["metadata.txt"]).toBe("head\n");
    expect(entries["data/seebeck.txt"]).toBe(
      "# head\nT [K]\tS [V/K]\n100\t0.0001\n150\t0.00015\n",
    );
    expect(entries["curves/fit.txt"]).toBe(
      "# head\nT [K]\tS [V/K]\trho [Ohm*m]\n100\t5\t7\n200\t6\t8\n",
    );
    expect(entries["graphs/chemical_potential.txt"]).toContain(
      "Chemical potential [eV]",
    );
  });
});

describe("the parameters as CSV", () => {
  test("a field with a comma or quote is quoted", () => {
    expect(csvField("plain")).toBe("plain");
    expect(csvField("a, b")).toBe('"a, b"');
    expect(csvField('say "x"')).toBe('"say ""x"""');
  });

  test("has a row for each parameter, and N1 and N2 apart", () => {
    const lines = parametersCsv({
      header: ["head"],
      mode: modeOf("dpb_s_rho"),
      selection: SELECTION,
      saved: { band_gap: 900 },
      fit: { status: "done", result: AT_BOUND },
    })
      .split("\n")
      .slice(0, -1);
    expect(lines[0]).toBe("# head");
    expect(lines[1]).toMatch(
      /^# The uncertainty of the values is not assessed\./,
    );
    expect(lines[2]).toBe("parameter,symbol,meaning,unit,value,status");
    expect(lines).toContain(
      "band_gap,E_g,position of band 2,eV,0.07755599935930661,at bound",
    );
    expect(lines.find((line) => line.startsWith("m_eff,"))).toMatch(
      /^m_eff,m₂\/m₁,"single-valley mass ratio m₂\/m₁, the sign sets the type of band 2",,/,
    );
    expect(lines.slice(-2)).toEqual([
      "band_1_degeneracy,N1,band degeneracies,,1,fixed",
      "band_2_degeneracy,N2,band degeneracies,,2,fixed",
    ]);
  });
});

test("export names the method of the fit that ran", () => {
  const lines = exportHeader({
    ...CONTEXT,
    fit: {
      status: "done",
      result: { ...RESULT, algorithm: "verified-sequential-v2" },
    },
  });
  expect(lines).toContain("Fitting method: verified-sequential-v2");
  expect(exportHeader(CONTEXT)).toContain("Fitting method: Unknown");
});

test("a stopped fit names the method the app asked for", () => {
  const store = createSessionStore();
  const run = store
    .getState()
    .fitRequested({ fitMode: "dpb_s", modes: [], start: { m_eff: 1 } });
  store.getState().fitEvent(run, { type: "started" });
  store.getState().fitStopped(run);
  expect(exportHeader({ ...CONTEXT, fit: store.getState().fit })).toContain(
    "Fitting method: verified-sequential-v2",
  );
});

test("a stopped three-band fit names the joint method", () => {
  const store = createSessionStore();
  const run = store
    .getState()
    .fitRequested({ fitMode: "tpb_s", modes: [], start: {} });
  store.getState().fitEvent(run, { type: "started" });
  store.getState().fitStopped(run);
  const selection = { ...CONTEXT.selection, model: "tpb" };
  expect(
    exportHeader({ ...CONTEXT, selection, fit: store.getState().fit }),
  ).toContain("Fitting method: fit-engine-v1");
});

test("with no fit, the header names no method", () => {
  expect(
    exportHeader({ ...CONTEXT, fit: { status: "idle" } }).some((line) =>
      line.startsWith("Fitting method"),
    ),
  ).toBe(false);
});

test("explicit parameter CSV carries typed density identity, and SPB exports omit DPB history", () => {
  const base = modeOf("dpb_s_rho");
  const explicitMode = {
    ...base,
    parameters: base.parameters
      .filter((parameter) => parameter.name !== "mu_300_k")
      .map((parameter) => ({
        ...parameter,
        name:
          parameter.name === "m_eff"
            ? "mass_ratio"
            : parameter.name === "band_gap"
              ? "band_offset_k"
              : parameter.name,
      })),
  };
  const selection = {
    ...SELECTION,
    parameterization: "explicit_density_v1" as const,
    bandConfiguration: "cb_cb" as const,
    netElectronDensityPerM3: 3e24,
    legacySource: "historic DPB snapshot",
  };
  const csv = parametersCsv({
    header: [],
    mode: explicitMode,
    selection,
    saved: { mass_ratio: 2 },
    fit: { status: "idle" },
  });
  expect(csv).toContain(
    "parameterization,parameterization,Representation,,explicit_density_v1,fixed",
  );
  expect(csv).toContain(
    "band_configuration,band_configuration,Band configuration,,cb_cb,fixed",
  );
  expect(csv).toContain(
    "net_electron_density_per_m3,n − p,Signed net electron density n − p,m^-3,3e+24,fixed",
  );
  expect(csv).toContain("mass_ratio,m₂/m₁");
  expect(csv).toContain("band_1_degeneracy");
  expect(
    exportHeader({
      ...CONTEXT,
      selection: { ...selection, model: "spb" },
    }).join("\n"),
  ).not.toContain("historic DPB snapshot");
});

test("every header names a slope of the band offset that is not 0", () => {
  const header = (bandOffsetSlopeEvPerK: number) =>
    exportHeader({
      ...CONTEXT,
      selection: {
        ...SELECTION,
        model: "dpb",
        parameterization: "explicit_potential_v1",
        bandOffsetSlopeEvPerK,
      },
    }).join("\n");

  expect(header(-2.2e-4)).toContain("dΔ/dT = -0.00022 eV/K, not fitted");
  expect(header(0)).not.toContain("dΔ/dT");
});

test("Fermi exports keep μ without a carrier-sign constraint", () => {
  const selection = {
    ...SELECTION,
    parameterization: "explicit_potential_v1" as const,
    bandConfiguration: "vb_cb" as const,
  };
  const csv = parametersCsv({
    header: [],
    mode: modeOf("dpb_s_rho"),
    selection,
    saved: { mu_300_k: -140 },
    fit: { status: "idle" },
  });
  expect(csv).toContain(
    "parameterization,parameterization,Representation,,explicit_potential_v1,fixed",
  );
  expect(csv).not.toContain("carrier_type");
  expect(csv).toContain("mu_300_k,μ");
  expect(csv).not.toContain("net_electron_density_per_m3");
  expect(exportHeader({ ...CONTEXT, selection }).join("\n")).toContain(
    "Parameterization: explicit_potential_v1; configuration: vb_cb",
  );
});

test("Fermi parameter exports use the same virgin start as live curves", () => {
  const selection = {
    ...SELECTION,
    parameterization: "explicit_potential_v1" as const,
    bandConfiguration: "vb_cb" as const,
  };
  const csv = parametersCsv({
    header: [],
    mode: modeOf("dpb_s_rho"),
    selection,
    saved: undefined,
    fit: {
      status: "idle",
    },
  });
  expect(csv).toMatch(/mu_300_k,μ,[^\n]*,-0\.008617333262145178,/);
});

test("Fermi exports retain an explicitly stored legacy carrier sign", () => {
  const selection = {
    ...SELECTION,
    parameterization: "explicit_potential_v1" as const,
    bandConfiguration: "vb_cb" as const,
    carrierType: "n" as const,
  };
  expect(
    parametersCsv({
      header: [],
      mode: modeOf("dpb_s_rho"),
      selection,
      saved: undefined,
      fit: {
        status: "idle",
      },
    }),
  ).toContain("carrier_type,carrier_type,Carrier type,,n,fixed");
  expect(exportHeader({ ...CONTEXT, selection }).join("\n")).toContain(
    "carrier type: n",
  );
});

const ABSOLUTE_MASS_MODE: Schema<"FitModeResponse"> = {
  ...modeOf("dpb_s_rho"),
  parameters: [
    {
      ...(modeOf("dpb_s_rho")
        .parameters[0] as Schema<"FitModeResponse">["parameters"][number]),
      name: "m1",
      role: "fitted",
    },
  ],
};

test("explicit parameter files record the effective prefit absolute-mass hold", () => {
  const selection = {
    ...SELECTION,
    parameterization: "explicit_potential_v1" as const,
  };
  expect(
    parametersCsv({
      header: [],
      mode: ABSOLUTE_MASS_MODE,
      selection,
      saved: { m1: 2 },
      fit: { status: "idle" },
    }),
  ).toMatch(/m1,m₁,[^\n]*,held at its value/);
  expect(
    parametersFile({
      header: [],
      mode: ABSOLUTE_MASS_MODE,
      selection,
      saved: { m1: 2 },
      fit: { status: "idle" },
    }),
  ).toMatch(/m₁[^\n]*\theld at its value/);
});

test("completed parameter exports use result holds and preserve a free absolute mass", () => {
  const selection = {
    ...SELECTION,
    parameterization: "explicit_potential_v1" as const,
  };
  expect(
    parametersCsv({
      header: [],
      mode: ABSOLUTE_MASS_MODE,
      selection,
      saved: { m1: 2 },
      fit: DONE,
      held: ["m1"],
    }),
  ).not.toMatch(/m1,m₁,[^\n]*,held at its value/);
  expect(
    parametersCsv({
      header: [],
      mode: ABSOLUTE_MASS_MODE,
      selection,
      saved: { m1: 2 },
      fit: { status: "done", result: { ...RESULT, held: ["m1"] } },
    }),
  ).toMatch(/m1,m₁,[^\n]*,held at its value/);
});

test("curve headers keep migration provenance without historical request measurements", () => {
  const legacySource = JSON.stringify({
    format: "seeband-session",
    version: 1,
    migration: { hallMassConvention: "single_valley", sourceValleyCount: 2 },
    content: {
      fit: {
        result: RESULT,
        request: {
          held: ["m_eff"],
          start: { m_eff: 2 },
          measurements: { seebeck: { values: [123456789] } },
        },
      },
    },
  });
  const header = exportHeader({
    ...CONTEXT,
    selection: { ...SELECTION, legacySource },
  }).join("\n");
  expect(header).toContain(
    '"migration":{"hallMassConvention":"single_valley","sourceValleyCount":2}',
  );
  expect(header).toContain('"held":["m_eff"]');
  expect(header).not.toContain('"measurements"');
  expect(header).not.toContain("123456789");
});

test("a historical result without a held list can export the recorded holds", () => {
  const legacy = { ...RESULT };
  Reflect.deleteProperty(legacy, "held");
  const csv = parametersCsv({
    header: [],
    mode: ABSOLUTE_MASS_MODE,
    selection: SELECTION,
    saved: { m1: 2 },
    fit: { status: "done", result: legacy },
    held: ["m1"],
  });
  expect(csv).toMatch(/m1,m₁,[^\n]*,held at its value/);
});

test("ionized structural B is exported as fixed with its user value", () => {
  const mode = modeOf("dpb_s");
  const b = modeOf("dpb_s_rho").parameters.find((p) => p.name === "B");
  assert(b);
  const described = {
    ...mode,
    parameter_overrides: {
      ionized: [
        {
          ...b,
          role: "fixed" as const,
          bounds_editable: false,
          fit_bounds: null,
          scattering: ["ionized"],
        },
      ],
    },
  };
  const csv = parametersCsv({
    header: [],
    mode: described,
    selection: { ...SELECTION, scattering: "ionized" },
    saved: { B: 9 },
    fit: { status: "idle" },
  });
  expect(csv.split("\n").find((line) => line.startsWith("B,B,"))).toMatch(
    /,9,fixed\r?$/,
  );
});

test("mixed parameter exports use the same active controls as the screen", () => {
  const selection = { ...SELECTION, scattering: "acPhDis" };
  const saved = { A: 2000, B: 2, C: 3, D: 4 };
  const rho = parametersCsv({
    header: [],
    mode: modeOf("dpb_s_rho"),
    selection,
    saved,
    fit: { status: "idle" },
    held: ["C"],
  });
  expect(rho).toContain("C,C,");
  expect(rho).toContain("D,D,");
  expect(rho).toContain(",3,held");
  const s = parametersCsv({
    header: [],
    mode: modeOf("dpb_s"),
    selection,
    saved,
    fit: { status: "idle" },
    held: ["C"],
  });
  for (const name of ["A", "B", "C", "D"]) {
    expect(s.split("\n").some((line) => line.startsWith(`${name},`))).toBe(
      false,
    );
  }
});

describe("the short files, by default", () => {
  const session: Pick<SessionState, "data"> = {
    data: {
      seebeck: {
        measurement: {
          temperature_k: [100, 150],
          values: [1e-4, 1.5e-4],
          points: 2,
          min_temperature_k: 100,
          max_temperature_k: 150,
          loaded_as: "seebeck",
        },
        source: { kind: "file", name: "s.txt" },
        extrapolated: false,
        text: "",
      },
    },
  };
  const parameters = {
    selection: SELECTION,
    saved: undefined,
    fit: DONE,
    held: [],
  };

  test("the short header keeps the fit's end, its RMSE and every issue, and no run record", () => {
    const header = exportShortHeader({
      ...CONTEXT,
      serverCoreVersion: "0.4.2",
      run: ["Bounds: everything"],
      rmse: ["RMSE S of the fitted curve: 2 %"],
      issues: [
        {
          id: "x",
          severity: "warning",
          text: "Something is off",
          quantities: [],
          place: "fit",
        } as unknown as ExportContext["issues"][number],
      ],
    });
    expect(header).toContain("Model DPB, fit mode S + ρ");
    expect(header).toContain("Fit converged, 2 iterations");
    expect(header).toContain("RMSE S of the fitted curve: 2 %");
    expect(header.some((line) => line.includes("Something is off"))).toBe(true);
    expect(header.some((line) => line.includes("Bounds"))).toBe(false);
    expect(header.some((line) => line.includes("core"))).toBe(false);
  });

  test("the short header keeps what qualifies the values: interpolation, S-only bands, adequacy", () => {
    const fit = {
      status: "done",
      result: {
        ...RESULT,
        diagnostics: {
          termination: "converged",
          engine: {
            band_parameters_from: "seebeck",
            conditional_on: ["mass_ratio"],
            errors: {},
          },
        },
      },
    } as unknown as FitState;
    const header = exportShortHeader({
      ...CONTEXT,
      fit,
      interpolation: ["Interpolation on"],
    });
    const full = exportHeader({ ...CONTEXT, fit });
    expect(header).toContain("Interpolation on");
    for (const line of full.filter(
      (line) => !line.startsWith("{") && !/core|Fitting method/i.test(line),
    )) {
      if (!line.startsWith("Band degeneracies")) {
        expect(header).toContain(line);
      }
    }
    expect(header.some((line) => line.startsWith("{"))).toBe(false);
  });

  test("text: the parameters as comments, then measured and fitted columns only", () => {
    const file = shortDataFile({
      header: ["head"],
      mode: modeOf("dpb_s_rho"),
      session,
      curve: {
        result: curves({ seebeck_v_per_k: [5, 6], resistivity_ohm_m: [7, 8] }),
        fitted: true,
      },
      parameters,
    });
    const lines = file.split("\n").slice(0, -1);
    const comments = lines.filter((line) => line.startsWith("#"));
    const rest = lines.filter((line) => !line.startsWith("#"));
    expect(comments[0]).toBe("# head");
    expect(comments).toContain("# Parameter\tValue\tStatus");
    expect(comments.some((line) => line.startsWith("# N1, N2"))).toBe(true);
    expect(rest[0]?.split("\t")).toEqual([
      "Temperature [K]",
      "Experimental Seebeck coefficient [V/K]",
      "Temperature [K]",
      "Fit Seebeck coefficient [V/K]",
      "Temperature [K]",
      "Fit electrical resistivity [Ohm*m]",
    ]);
    expect(rest.slice(1)).toEqual([
      "100\t0.0001\t100\t5\t100\t7",
      "150\t0.00015\t200\t6\t200\t8",
    ]);
    expect(file).not.toMatch(/Pre-fit|Interpolated/);
  });

  test("with no fit, the curve is the model's of the values in use", () => {
    const file = shortDataFile({
      header: [],
      mode: modeOf("dpb_s"),
      session,
      curve: { result: curves({ seebeck_v_per_k: [5, 6] }), fitted: false },
      parameters: { ...parameters, fit: { status: "idle" } as FitState },
    });
    expect(file).toContain(
      "Model Seebeck coefficient [V/K], current values, not fitted",
    );
    expect(file).not.toContain("Fit Seebeck");
  });

  test("CSV: experimental and fit rows only, below the parameters", () => {
    const lines = shortCsvFile({
      header: ["head"],
      mode: modeOf("dpb_s"),
      session,
      curve: { result: curves({ seebeck_v_per_k: [5, 6] }), fitted: true },
      parameters,
    })
      .split("\n")
      .slice(0, -1)
      .filter((line) => !line.startsWith("#"));
    expect(lines).toEqual([
      "quantity,curve,temperature_k,value,unit",
      "seebeck,experimental,100,0.0001,V/K",
      "seebeck,experimental,150,0.00015,V/K",
      "seebeck,fit,100,5,V/K",
      "seebeck,fit,200,6,V/K",
    ]);
  });
});

describe("the full summary's other curves", () => {
  const graphs = [
    {
      kind: "power_factor",
      result: curves({ power_factor_w_per_m_k2: [1e-3, 2e-3] }),
    },
    {
      kind: "chemical_potential",
      result: curves({ chemical_potential_k: [10, 20] }),
    },
  ];
  const points = {
    power_factor_w_per_m_k2: { temperature_k: [150], values: [1.5e-3] },
  };

  test("as columns, each graph on its own temperatures, energies in the screen's unit", () => {
    const columns = derivedColumns(graphs, points, {
      unit: "eV",
      per_kelvin: 0.5,
    });
    expect(columns.map(({ legend }) => legend)).toEqual([
      "Temperature [K]",
      "Power factor S^2/rho [W/(m*K^2)]",
      "Temperature [K]",
      "Chemical potential [eV]",
      "Temperature [K]",
      "Calculated from the measurements: Power factor S^2/rho [W/(m*K^2)]",
    ]);
    expect(columns[3]?.values).toEqual([5, 10]);
  });

  test("as CSV rows, named as the API names them", () => {
    expect(derivedRows(graphs, points, true)).toEqual([
      "power_factor_w_per_m_k2,fit,100,0.001,W/(m*K^2)",
      "power_factor_w_per_m_k2,fit,200,0.002,W/(m*K^2)",
      "chemical_potential_k,fit,100,10,K",
      "chemical_potential_k,fit,200,20,K",
      "power_factor_w_per_m_k2,experimental,150,0.0015,W/(m*K^2)",
    ]);
  });

  test("a ZIP holds the charts saved as drawn, and names those with nothing to draw", () => {
    const entries = zipEntries({
      header: ["head"],
      mode: modeOf("dpb_s"),
      session: {
        data: {},
        interpolation: {
          enabled: false,
          loading: false,
          values: {},
          failed: [],
          failure: null,
        },
      },
      preFit: null,
      fitted: null,
      parameters: "parameters",
      graphs: [],
      energy: { unit: "K", per_kelvin: 1 },
      missing: [],
      drawn: {
        files: { pisarenko: "x,y\n" },
        absent: [{ tab: "jonker", failed: false }],
      },
    });
    expect(entries["graphs/pisarenko.csv"]).toBe("x,y\n");
    expect(entries["metadata.txt"]).toContain(
      "Not in this ZIP: graphs/jonker.csv",
    );
  });
});
