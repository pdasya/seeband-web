// @vitest-environment node
import { expect, test } from "vitest";

import { MODELS } from "@e2e/support/models";
import type { SessionData } from "@entities/measurement";
import { createSessionStore, type SessionState } from "@entities/session";
import type { Schema } from "@shared/api";

import { exportHeader } from "./export-files";
import { runLines, unitSummary } from "./run-record";

const modes = (MODELS.models as Schema<"ModelResponse">[]).flatMap(
  ({ fit_modes: fitModes }) => fitModes,
);
const MODE = modes.find(
  ({ id }) => id === "dpb_s_rho",
) as Schema<"FitModeResponse">;

const MEASUREMENT = {
  temperature_k: [100, 200],
  values: [1e-4, 2e-4],
  points: 2,
  min_temperature_k: 100,
  max_temperature_k: 200,
};

/** S from a file in µV/K, chosen, with temperature in °C from its header, and a doubt. */
const SEEBECK: SessionData = {
  measurement: { ...MEASUREMENT, loaded_as: "seebeck" },
  source: { kind: "file", name: "s.txt" },
  extrapolated: false,
  text: "",
  readAs: [
    { column: 0, role: "temperature", unit: "C", unit_source: "header" },
    { column: 1, role: "seebeck", unit: "uV/K", unit_source: "chosen" },
  ],
  unitDoubts: [{ code: "implausible_magnitude", direction: "above" }],
  unitConfirmed: true,
};
const RESISTIVITY: SessionData = {
  measurement: { ...MEASUREMENT, loaded_as: "resistivity" },
  source: { kind: "file", name: "rho.txt" },
  extrapolated: false,
  text: "",
  readAs: [
    { column: 0, role: "temperature", unit: "K", unit_source: "default" },
    { column: 1, role: "resistivity", unit: "Ohm*m", unit_source: "default" },
  ],
};

const RESULT: Schema<"FitResponse"> = {
  parameters: { m_eff: 0.5, band_gap: 900, mu_300_k: -50, A: 4e4, B: 1 },
  status: "converged",
  iterations: 3,
  algorithm: "verified-sequential-v2",
  parameter_errors: {},
  parameter_status: {},
  at_bounds: [],
  known_issues: [],
  held: ["B"],
};

const session = (): SessionState => {
  const store = createSessionStore();
  store.setState({
    data: { seebeck: SEEBECK, resistivity: RESISTIVITY },
    selection: {
      ...store.getState().selection,
      model: "dpb",
      fitMode: "dpb_s_rho",
      scattering: "acPh",
      minTemperatureK: 150,
      maxTemperatureK: 800,
    },
    fit: { status: "done", result: RESULT },
    fitStartValues: { m_eff: 1, band_gap: 1000, mu_300_k: -100 },
    fitStartNet: { min_temperature_k: 300, max_temperature_k: 800 },
    customBounds: { dpb_s_rho: { band_gap: { lower: 500, upper: 1500 } } },
    held: { dpb_s_rho: ["B"] },
  });

  return store.getState();
};

const RMSE = {
  seebeck: { value: 1.1e-6, unit: "V/K" },
  resistivity: { value: 22, unit: "%" },
};

test("a run names its files, columns, units and where each unit came from", () => {
  const lines = runLines(session(), MODE, RMSE, true);

  expect(lines).toContain("S: 2 measured points, 1 within the fit range");
  expect(lines.find((line) => line.startsWith("Values in use: "))).toMatch(
    /^Values in use: m₂\/m₁ = /,
  );
  expect(lines).toContain(
    'Input S: file "s.txt"; T in column 1, in °C (named in the file\'s header); S in column 2, in µV/K (chosen by the user)',
  );
  expect(lines).toContain(
    'Input ρ: file "rho.txt"; T in column 1, in K (SI, as nothing named a unit); ρ in column 2, in Ω·m (SI, as nothing named a unit)',
  );
  expect(lines.find((line) => line.startsWith("Unit in doubt for S"))).toMatch(
    /^Unit in doubt for S, and the user confirmed the values: /,
  );
});

test("a run names its start and its source, its bounds, the held and the RMSE", () => {
  const lines = runLines(session(), MODE, RMSE, true);

  expect(lines.find((line) => line.startsWith("Start values"))).toMatch(
    /^Start values, from the neural net's guess from its net for 300-800 K where it gave a value, else the fit screen: m₂\/m₁ = 1, E_g = 0\.08617\d* eV/,
  );
  const bounds = lines.find((line) => line.startsWith("Bounds: ")) ?? "";
  expect(bounds).toMatch(
    /E_g 0\.043\d* eV to 0\.129\d* eV \(set by the user\)/,
  );
  expect(bounds).not.toContain("B ");
  expect(lines).toContain("Held at their values: B");
  expect(lines).toContain("RMSE S of the fitted curve: 0.0000011 V/K");
  expect(lines).toContain("RMSE ρ of the fitted curve: 22 %");
});

test("with interpolation on, a quantity it failed for is named", () => {
  const state = session();
  const lines = runLines(
    {
      ...state,
      interpolation: {
        ...state.interpolation,
        enabled: true,
        failed: ["seebeck", "hall"],
      },
    },
    MODE,
    null,
    false,
  );
  expect(lines).toContain("Interpolation on");
  // A fit cannot use data whose interpolation failed; R_H is not in this mode.
  expect(lines).toContain(
    "Interpolation failed for S, so a fit cannot use their data until it works or is turned off",
  );
});

test("the export header carries what the run used", () => {
  const state = session();
  const header = exportHeader({
    appVersion: "1.0.0 (commit abc)",
    apiVersion: null,
    date: "2026-11-16",
    modelId: "dpb",
    modeLabel: "S+rho",
    selection: state.selection,
    degeneracy: true,
    fit: state.fit,
    demo: false,
    issues: [],
    run: runLines(state, MODE, RMSE, true),
  });
  expect(header[0]).toBe("SeeBand Web 1.0.0 (commit abc)");
  expect(header).toContain("Held at their values: B");
});

test("the results subtitle names each unit read, °C, and an open doubt", () => {
  const state = session();
  expect(unitSummary(state.data, MODE)).toEqual([
    "S in µV/K, T in °C, unit in doubt, confirmed",
    "ρ in Ω·m",
  ]);
  expect(
    unitSummary(
      { ...state.data, seebeck: { ...SEEBECK, unitConfirmed: false } },
      MODE,
    )[0],
  ).toBe("S in µV/K, T in °C, unit in doubt");
});

test("run records describe virgin Fermi starts consistently with the live request", () => {
  const state = session();
  state.selection = {
    ...state.selection,
    parameterization: "explicit_potential_v1",
    bandConfiguration: "vb_cb",
    carrierType: "n",
  };
  state.parameters = {};
  state.fit = { status: "idle" };
  expect(runLines(state, MODE, null, false).join("\n")).toContain(
    "μ = -0.00861733326215 eV",
  );
});

const EXPLICIT_MODE: Schema<"FitModeResponse"> = {
  ...MODE,
  parameters: [
    ...MODE.parameters,
    {
      ...(MODE
        .parameters[0] as Schema<"FitModeResponse">["parameters"][number]),
      name: "m1",
      role: "fitted",
    },
  ],
};

test("explicit prefit records the automatically held absolute mass without its bounds", () => {
  const state = session();
  state.fit = { status: "idle" };
  state.selection.parameterization = "explicit_potential_v1";
  const lines = runLines(state, EXPLICIT_MODE, null, false);
  expect(lines).toContain("Held at their values: B, m₁");
  expect(lines.find((line) => line.startsWith("Bounds: "))).not.toMatch(
    /(?:Bounds: |; )m₁ /,
  );
});

test("completed records use the submitted constraints even after settings change", () => {
  const store = createSessionStore();
  const initial = session();
  store.setState({
    selection: initial.selection,
    customBounds: initial.customBounds,
    held: initial.held,
  });
  const run = store
    .getState()
    .fitRequested({ fitMode: MODE.id, modes: [], start: {} });
  store.getState().fitEvent(run, { type: "done", result: RESULT });
  const state = store.getState();
  const lines = runLines(
    { ...state, held: { [MODE.id]: ["m_eff"] }, customBounds: {} },
    MODE,
    null,
    true,
  );
  expect(lines).toContain("Held at their values: B");
  expect(lines.find((line) => line.startsWith("Bounds: "))).toContain(
    "(set by the user)",
  );
});

test("a completed free absolute-mass run overrides the current automatic hold", () => {
  const state = session();
  state.selection.parameterization = "explicit_potential_v1";
  const lines = runLines(state, EXPLICIT_MODE, null, true);
  expect(lines.find((line) => line.startsWith("Bounds: "))).toMatch(
    /(?:Bounds: |; )m₁ /,
  );
  expect(lines).toContain("Held at their values: B");
});

test("restored request bounds take precedence over the current UI bounds", () => {
  const state = session();
  state.restored = {
    saved: "2026-11-01",
    appVersion: "test",
    fitCoreVersion: null,
    serverCoreVersion: null,
    stale: false,
    result: RESULT,
    request: {
      model: "dpb",
      fit_mode: MODE.id,
      start: {},
      min_temperature_k: 100,
      max_temperature_k: 200,
      measurements: {},
      bounds: { band_gap: { lower: 100, upper: 200 } },
    },
  };
  const bounds = runLines(state, MODE, null, true).find((line) =>
    line.startsWith("Bounds: "),
  );
  expect(bounds).toContain("E_g 0.00861733326215 eV to 0.0172346665243 eV");
  const old = { ...RESULT };
  Reflect.deleteProperty(old, "held");
  state.fit = { status: "done", result: old };
  state.restored.result = old;

  if (state.restored.request) {
    state.restored.request.held = ["m_eff"];
  }
  expect(runLines(state, MODE, null, true).join("\n")).toContain(
    "Held at their values: m₂/m₁",
  );

  if (state.restored.request !== null) {
    delete state.restored.request.bounds;
  }
  expect(
    runLines(state, MODE, null, true).find((line) =>
      line.startsWith("Bounds: "),
    ),
  ).not.toContain("(set by the user)");
});

test("an explicit Hall prefit can leave absolute mass free", () => {
  const state = session();
  state.fit = { status: "idle" };
  state.selection = {
    ...state.selection,
    fitMode: "dpb_s_rho_rh",
    parameterization: "explicit_potential_v1",
    fitAbsoluteMass: true,
  };
  const lines = runLines(
    state,
    { ...EXPLICIT_MODE, id: "dpb_s_rho_rh" },
    null,
    false,
  );
  expect(lines.find((line) => line.startsWith("Bounds: "))).toMatch(
    /(?:Bounds: |; )m₁ /,
  );
  expect(lines.join("\n")).not.toContain("Held at their values: m₁");
});

test("a fit names the bounds it ran within, and none of μ where it had none", () => {
  const state = session();
  const band_gap = { lower: 100, upper: 200 };
  state.fit = {
    status: "done",
    result: { ...RESULT, accepted: { bounds: { band_gap } } },
  };
  const bounds = runLines(state, MODE, null, true).find((line) =>
    line.startsWith("Bounds: "),
  );
  expect(bounds).toContain("E_g 0.00861733326215 eV to 0.0172346665243 eV");
  expect(bounds).not.toContain("μ ");
});
