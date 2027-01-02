// @vitest-environment node
import { expect, test } from "vitest";

import type { SessionData } from "@entities/measurement/@x/session";
import type { Schema } from "@shared/api";
import { sha256, sha256Hex } from "@shared/lib/sha256";

import {
  checksum,
  readSessionFile,
  restoredSession,
  SESSION_VERSION,
  type SessionFile,
  sessionFile,
} from "./session-file";
import { createSessionStore, type FitRun, type SessionState } from "./store";

const SEEBECK: SessionData = {
  measurement: {
    temperature_k: [100, 200, 300],
    values: [1e-4, 2e-4, 3e-4],
    points: 3,
    min_temperature_k: 100,
    max_temperature_k: 300,
    loaded_as: "seebeck",
  },
  source: { kind: "file", name: "s.txt" },
  extrapolated: false,
  text: "T S\n100 100\n200 200\n300 300\n",
  mapping: [
    { column: 0, role: "temperature", unit: "K" },
    { column: 1, role: "seebeck", unit: "uV/K" },
  ],
  readAs: [
    { column: 0, role: "temperature", unit: "K", unit_source: "default" },
    { column: 1, role: "seebeck", unit: "uV/K", unit_source: "chosen" },
  ],
  unitDoubts: [{ code: "implausible_magnitude", direction: "above" }],
  unitConfirmed: true,
};

const RESULT: Schema<"FitResponse"> = {
  parameters: { m_eff: 0.5, band_gap: 900, mu_300_k: -50 },
  status: "converged",
  core_version: "0.3.0",
  algorithm: "verified-sequential-v2",
  parameter_errors: {},
  parameter_status: { m_eff: "estimated" },
  at_bounds: [],
  known_issues: [],
  held: [],
};

const REQUEST: Schema<"FitApiRequest"> = {
  model: "dpb",
  fit_mode: "dpb_s",
  start: { m_eff: 1 },
  min_temperature_k: 50,
  max_temperature_k: 800,
  measurements: { seebeck: { temperature_k: [100], values: [1e-4] } },
};

/** A session with data, settings, a held parameter, custom bounds and a finished fit. */
const session = (): SessionState => {
  const store = createSessionStore();
  store.setState({
    data: { seebeck: SEEBECK },
    otherSource: { data: { seebeck: SEEBECK }, singleFile: null },
    chartPanels: ["seebeck", "chemical_potential", "resistivity", "hall"],
    savedModelSettings: {
      spb: {
        fitMode: "spb_s",
        scattering: "acPh",
        band1Degeneracy: 1,
        band2Degeneracy: 1,
      },
    },
    selection: {
      ...store.getState().selection,
      model: "dpb",
      parameterization: "explicit_potential_v1",
      bandConfiguration: "vb_cb",
      fitMode: "dpb_s",
      scattering: null,
      band2Degeneracy: 3,
      minTemperatureK: 50,
      maxTemperatureK: 800,
    },
    parameters: { dpb_s: { m_eff: 0.5, band_gap: 900, mu_300_k: -50 } },
    customBounds: { dpb_s: { band_gap: { lower: 500, upper: 1500 } } },
    held: { dpb_s: ["mu_300_k"] },
    interpolation: { ...store.getState().interpolation, enabled: true },
    fit: { status: "done", result: RESULT },
    fitStartValues: { m_eff: 1, band_gap: 1000, mu_300_k: -50 },
    fitStartNet: { min_temperature_k: 300, max_temperature_k: 800 },
  });

  return store.getState();
};

const VERSIONS = {
  appVersion: "1.0.0 (commit abc)",
  apiVersion: "1.0.0 (commit def)",
  saved: "2026-11-16T12:00:00.000Z",
};

const saved = async (state = session()): Promise<string> =>
  JSON.stringify(await sessionFile(state, VERSIONS, () => REQUEST));

/** The file as an app that wrote `version` left it. */
const asVersion = async (
  file: SessionFile,
  version: SessionFile["version"],
): Promise<SessionFile> => {
  const copy = structuredClone({ ...file, version });

  if (version < 3) {
    delete copy.content.ionizedBInputs;
  }
  copy.checksum = await checksum(copy.content);

  return copy;
};

const opened = async (text: string): Promise<SessionFile> => {
  const read = await readSessionFile(text);

  if (!("session" in read)) {
    throw new Error(read.problem);
  }

  return read.session;
};

const restoredInto = (file: SessionFile) => {
  const store = createSessionStore();
  store.getState().restoreSession(restoredSession(file.content), {
    saved: file.saved,
    appVersion: file.appVersion,
    fitCoreVersion: "0.3.0",
    serverCoreVersion: "0.4.0",
  });

  return store;
};

test("a saved session loads back into a new one as it was, its fit not run again", async () => {
  const after = restoredInto(await opened(await saved())).getState();
  const before = session();

  for (const key of [
    "data",
    "otherSource",
    "chartPanels",
    "savedModelSettings",
    "selection",
    "parameters",
    "customBounds",
    "held",
    "fit",
    "fitStartValues",
    "fitStartNet",
    "fitStartNumerical",
  ] as const) {
    expect(after[key], key).toEqual(before[key]);
  }
  expect(after.interpolation.enabled).toBe(true);
  expect(after.restored?.request).toEqual(REQUEST);
});

test("every run of the session is saved and opens again, to compare on Results", async () => {
  const base = session();
  const run = (number: number, gap: number): FitRun => ({
    number,
    finishedAt: `2026-12-13T10:0${String(number)}:00.000Z`,
    selection: base.selection,
    parameters: { m_eff: 0.5, band_gap: gap, mu_300_k: -50 },
    start: { m_eff: 1, band_gap: 1000, mu_300_k: -50 },
    customBounds: { band_gap: { lower: 500, upper: 1500 } },
    held: ["mu_300_k"],
    data: { seebeck: SEEBECK },
    interpolation: { ...base.interpolation, loading: true },
    result: { ...RESULT, parameters: { ...RESULT.parameters, band_gap: gap } },
  });
  const runs = [run(1, 800), run(2, 900), run(3, 950)];
  const file = await opened(await saved({ ...base, runs }));
  expect(file.content.runs).toHaveLength(3);

  const after = restoredInto(file).getState();
  expect(after.runs.map(({ number }) => number)).toEqual([1, 2, 3]);
  expect(after.runs.map(({ result }) => result.parameters.band_gap)).toEqual([
    800, 900, 950,
  ]);
  // Nothing was loading when the file was read.
  expect(after.runs.every(({ interpolation }) => !interpolation.loading)).toBe(
    true,
  );
});

test("runs fitted to the loaded data, or to the same data, share them again when opened", async () => {
  const base = session();
  const other = { seebeck: { ...SEEBECK, text: "T S\n300 2e-4\n" } };
  const run = (number: number, data: FitRun["data"]): FitRun => ({
    number,
    finishedAt: "2026-12-13T10:00:00.000Z",
    selection: base.selection,
    parameters: { m_eff: 0.5, band_gap: 900, mu_300_k: -50 },
    start: null,
    customBounds: {},
    held: [],
    data,
    interpolation: base.interpolation,
    result: RESULT,
  });
  const runs = [
    run(1, base.data),
    run(2, other),
    run(3, { ...other }),
    run(4, base.data),
  ];
  const after = restoredInto(
    await opened(await saved({ ...base, runs })),
  ).getState();

  expect(after.runs[0]?.data).toBe(after.data);
  expect(after.runs[3]?.data).toBe(after.data);
  expect(after.runs[2]?.data).toBe(after.runs[1]?.data);
  expect(after.runs[1]?.data).not.toBe(after.data);
  expect(after.runs[1]?.data).toEqual(other);
});

test("a session without runs saves no runs, and an older file opens with none", async () => {
  const file = await opened(await saved());
  expect(file.content).not.toHaveProperty("runs");
  expect(restoredInto(file).getState().runs).toEqual([]);
});

test("a damaged run is refused, as any other field", async () => {
  const text = await saved({
    ...session(),
    runs: [
      {
        number: 1,
        finishedAt: "x",
        selection: session().selection,
        parameters: {},
        start: null,
        customBounds: {},
        held: [],
        data: {},
        interpolation: session().interpolation,
        result: RESULT,
      },
    ],
  });
  const broken = JSON.parse(text) as SessionFile;
  const [first] = broken.content.runs as unknown as { number: string }[];

  if (first === undefined) {
    throw new Error("no run saved");
  }
  first.number = "one";
  broken.checksum = await checksum(broken.content);
  expect(await readSessionFile(JSON.stringify(broken))).toEqual({
    problem: "invalid",
  });
});

test("saved guess origins survive restoration while legacy starts remain manual", async () => {
  const before = session();
  before.guessedParameters = { dpb_s: { band_gap: 900 } };
  const file = await sessionFile(before, VERSIONS, () => REQUEST);
  const after = restoredInto(await opened(JSON.stringify(file))).getState();
  expect(after.guessedParameters).toEqual({ dpb_s: { band_gap: 900 } });

  delete file.content.guessedParameters;
  file.checksum = await checksum(file.content);
  const legacy = restoredInto(await opened(JSON.stringify(file))).getState();
  expect(legacy.parameters).toEqual(before.parameters);
  expect(legacy.guessedParameters).toEqual({});
});

test("saving a restored session again keeps the request of its fit as it was", async () => {
  const store = restoredInto(await opened(await saved()));
  // Today the request could not be built, as interpolation is on its way after a restore.
  const again = await sessionFile(store.getState(), VERSIONS, () => null);
  expect(again.content.fit?.request).toEqual(REQUEST);
});

test("the request of a new fit is that of its start values", async () => {
  const seen: SessionState[] = [];
  await sessionFile(session(), VERSIONS, (state) => {
    seen.push(state);

    return REQUEST;
  });
  expect(seen[0]?.parameters.dpb_s).toEqual({
    m_eff: 1,
    band_gap: 1000,
    mu_300_k: -50,
  });
});

test("a restored fit that no longer matches its inputs goes, and says so", async () => {
  const store = restoredInto(await opened(await saved()));
  store.getState().restoredFitStale();
  expect(store.getState().fit.status).toBe("idle");
  expect(store.getState().restored?.stale).toBe(true);
});

test("a new fit replaces what the file said of its fit", async () => {
  const store = restoredInto(await opened(await saved()));
  store
    .getState()
    .fitRequested({ fitMode: "dpb_s", modes: [], start: { m_eff: 1 } });
  expect(store.getState().restored).toBeNull();
});

test.each([
  ["not_json", "{"],
  ["not_a_session", JSON.stringify({ format: "other" })],
  [
    "newer_version",
    JSON.stringify({ format: "seeband-session", version: SESSION_VERSION + 1 }),
  ],
  [
    "invalid",
    JSON.stringify({ format: "seeband-session", version: SESSION_VERSION }),
  ],
  // An older version with no migration to it is not one this app wrote.
  ["invalid", JSON.stringify({ format: "seeband-session", version: 0 })],
])("a file that is %s is refused", async (problem, text) => {
  expect(await readSessionFile(text)).toEqual({ problem });
});

/** A saved file with one change made to its content, its checksum worked out again. */
const edited = async (
  change: (content: Record<string, unknown>) => void,
): Promise<string> => {
  const file = JSON.parse(await saved()) as {
    content: Record<string, unknown>;
    checksum: string;
  };
  change(file.content);
  file.checksum = await checksum(file.content as never);

  return JSON.stringify(file);
};

test.each([
  [
    "a fit result with no known issues",
    (content: Record<string, unknown>) => {
      delete (content.fit as { result: Record<string, unknown> }).result
        .known_issues;
    },
  ],
  [
    "a slope of Δ in the result as text",
    (content: Record<string, unknown>) => {
      (content.fit as { result: Record<string, unknown> }).result.accepted = {
        bounds: {},
        band_offset_slope_ev_per_k: "0.0003",
      };
    },
  ],
  [
    "a fit range as text",
    (content: Record<string, unknown>) => {
      (content.selection as Record<string, unknown>).minTemperatureK = "10";
    },
  ],
  [
    "a bound that is not a number",
    (content: Record<string, unknown>) => {
      content.customBounds = { dpb_s: { band_gap: { lower: "a", upper: 1 } } };
    },
  ],
  [
    "a quantity the app has not",
    (content: Record<string, unknown>) => {
      content.data = { thermopower: SEEBECK };
    },
  ],
])("a file with %s is refused, though its checksum fits", async (_, change) => {
  expect(await readSessionFile(await edited(change))).toEqual({
    problem: "invalid",
  });
});

test("a number too large for a double is refused, not read as Infinity", async () => {
  const text = (await saved()).replace('"band_gap":900', '"band_gap":1e999');
  expect(text).toContain("1e999");
  expect(await readSessionFile(text)).toEqual({ problem: "invalid" });
});

test("a change to the content shows, the units' confirmation included", async () => {
  const file = JSON.parse(await saved()) as {
    content: { data: { seebeck: { unitConfirmed: boolean } } };
  };
  file.content.data.seebeck.unitConfirmed = false;
  expect(await readSessionFile(JSON.stringify(file))).toEqual({
    problem: "checksum",
  });
});

test("a file too large is refused before it is parsed", async () => {
  expect(await readSessionFile(" ".repeat(50_000_001))).toEqual({
    problem: "too_large",
  });
});

test("the plain SHA-256 gives the browser's digest, at each length its padding turns on", async () => {
  for (const length of [0, 3, 55, 56, 63, 64, 65, 1000]) {
    const bytes = new Uint8Array(length).map((_, i) => (i * 7 + 3) % 256);
    const browser = new Uint8Array(
      await crypto.subtle.digest("SHA-256", bytes),
    );
    expect([...sha256(bytes)], String(length)).toEqual([...browser]);
  }
  expect(await sha256Hex(new TextEncoder().encode("abc"))).toBe(
    "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
  );
});

test("explicit density session preserves representation and historical provenance", async () => {
  const state = session();
  state.selection = {
    ...state.selection,
    parameterization: "explicit_density_v1",
    bandConfiguration: "cb_cb",
    netElectronDensityPerM3: 2e24,
    fitAbsoluteMass: true,
    legacySource: '{"version":1,"original":"kept"}',
  };
  const file = await sessionFile(
    state,
    { appVersion: "test", apiVersion: "test", saved: "2026-11-20T00:00:00Z" },
    () => null,
  );
  const read = await readSessionFile(JSON.stringify(file));
  expect("session" in read).toBe(true);

  if ("session" in read) {
    expect(restoredSession(read.session.content).selection).toEqual(
      state.selection,
    );
  }
});

test("version 2 requires a coherent explicit representation and rejects v1 explicit payloads", async () => {
  const state = session();
  state.selection = {
    ...state.selection,
    parameterization: "explicit_density_v1",
    bandConfiguration: "vb_cb",
    netElectronDensityPerM3: 0,
  };
  const file = await sessionFile(
    state,
    { appVersion: "test", apiVersion: null, saved: "2026-11-20T00:00:00Z" },
    () => null,
  );
  expect(
    await readSessionFile(JSON.stringify(await asVersion(file, 1))),
  ).toEqual({ problem: "invalid" });
  const old = await asVersion(file, 2);
  expect("session" in (await readSessionFile(JSON.stringify(old)))).toBe(true);
  delete old.content.selection.bandConfiguration;
  old.checksum = await checksum(old.content);
  expect(await readSessionFile(JSON.stringify(old))).toEqual({
    problem: "invalid",
  });
});

test("DPB saves with the slope of its band offset", async () => {
  const state = session();
  state.selection = {
    ...state.selection,
    parameterization: "explicit_potential_v1",
    bandConfiguration: "vb_vb",
    bandOffsetSlopeEvPerK: 2.2e-4,
  };
  state.parameters = { dpb_s: { mu_300_k: -61, band_offset_k: -900 } };
  const file = await opened(await saved(state));
  expect(file.version).toBe(6);
  const { selection, parameters } = restoredInto(file).getState();
  expect(selection).toMatchObject({
    parameterization: "explicit_potential_v1",
    bandOffsetSlopeEvPerK: 2.2e-4,
  });
  expect(parameters.dpb_s).toEqual({ mu_300_k: -61, band_offset_k: -900 });
});

test("version 6 has no bands filled by E_F, and no DPB without its band order", async () => {
  const state = session();
  const refused = async (selection: SessionState["selection"]) =>
    readSessionFile(await saved({ ...state, selection }));
  expect(
    await refused({
      ...state.selection,
      parameterization: "explicit_fermi_v1",
    }),
  ).toEqual({ problem: "invalid" });
  const signedMass = { ...state.selection };
  delete signedMass.parameterization;
  expect(await refused(signedMass)).toEqual({ problem: "invalid" });
});

test("versions 4 and 5 still open, each with the filling it had", async () => {
  const file = await sessionFile(session(), VERSIONS, () => REQUEST);
  const potential = await asVersion(file, 5);
  expect("session" in (await readSessionFile(JSON.stringify(potential)))).toBe(
    true,
  );
  file.content.selection.parameterization = "explicit_fermi_v1";
  file.content.parameters = { dpb_s: { fermi_energy: -50 } };
  const fermi = await asVersion(file, 4);
  const read = await readSessionFile(JSON.stringify(fermi));

  if (!("session" in read)) {
    throw new Error(read.problem);
  }
  expect(read.session.content.parameters).toEqual({
    dpb_s: { fermi_energy: -50 },
  });
  // Neither is the other's version.
  for (const [wrong, version] of [
    [file, 5],
    [potential, 4],
  ] as const) {
    expect(
      await readSessionFile(JSON.stringify(await asVersion(wrong, version))),
    ).toEqual({ problem: "invalid" });
  }
});

test("a slope past what the server takes is refused", async () => {
  const state = session();
  state.selection = {
    ...state.selection,
    parameterization: "explicit_potential_v1",
    bandConfiguration: "vb_vb",
    bandOffsetSlopeEvPerK: 0.2,
  };
  expect(await readSessionFile(await saved(state))).toEqual({
    problem: "invalid",
  });
});

test("explicit DPB identity survives saving while SPB is selected", async () => {
  const state = session();
  state.selection = {
    ...state.selection,
    model: "spb",
    fitMode: "spb_s",
    parameterization: "explicit_density_v1",
    bandConfiguration: "cb_cb",
    netElectronDensityPerM3: 3e24,
  };
  state.parameters.dpb_s_rho = { mass_ratio: 2, band_offset_k: 600, m1: 1.7 };
  const file = await sessionFile(
    state,
    { appVersion: "test", apiVersion: null, saved: "2026-11-20T00:00:00Z" },
    () => null,
  );
  expect(file.version).toBe(6);
  const read = await readSessionFile(JSON.stringify(file));

  if (!("session" in read)) {
    throw new Error("Explicit inactive DPB session was rejected");
  }
  expect(read.session.content.parameters.dpb_s_rho).toEqual({
    mass_ratio: 2,
    band_offset_k: 600,
    m1: 1.7,
  });
  expect(read.session.content.selection.bandConfiguration).toBe("cb_cb");
});

test("historical ionized controls preserve rho bounds and holds and ignore dormant S-only B", async () => {
  const state = session();
  state.selection = {
    ...state.selection,
    model: "dpb",
    scattering: "ionized",
    fitMode: "dpb_s_rho",
  };
  state.parameters = { dpb_s: { B: 7 }, dpb_s_rho: { B: 1.05 } };
  state.held = { dpb_s_rho: ["B"] };
  state.customBounds = {};
  const file = await sessionFile(
    state,
    { appVersion: "old", apiVersion: "old", saved: "2026-11-20" },
    () => null,
  );
  delete file.content.selection.parameterization;
  delete file.content.selection.bandConfiguration;
  delete file.content.ionizedBInputs;
  delete file.content.sOnlyWeightInputs;
  file.version = 1;
  file.checksum = await checksum(file.content);
  const oldContent = JSON.stringify(file.content);
  const loaded = await readSessionFile(JSON.stringify(file));
  expect("session" in loaded).toBe(true);
  const restored = restoredSession(file.content);
  expect(restored.parameters.dpb_s?.B).toBe(1);
  expect(restored.parameters.dpb_s_rho?.B).toBe(1.05);
  expect(restored.customBounds.dpb_s_rho?.B).toEqual({
    lower: 0.9,
    upper: 1.1,
  });
  expect(restored.held.dpb_s_rho).toEqual(["B"]);
  expect(JSON.stringify(file.content)).toBe(oldContent);
  file.content.customBounds = {
    dpb_s_rho: { B: { lower: 0.95, upper: 1.07 } },
  };
  expect(restoredSession(file.content).customBounds.dpb_s_rho?.B).toEqual({
    lower: 0.95,
    upper: 1.07,
  });
});

test("new explicit sessions retain user S-only B and wide rho defaults on reopen", async () => {
  const state = session();
  state.selection = {
    ...state.selection,
    model: "dpb",
    parameterization: "explicit_density_v1",
    bandConfiguration: "vb_cb",
    netElectronDensityPerM3: 1e24,
    scattering: "ionized",
    fitMode: "dpb_s",
  };
  state.parameters = { dpb_s: { B: 9 } };
  state.customBounds = {};
  const file = await sessionFile(
    state,
    { appVersion: "new", apiVersion: "new", saved: "2026-11-20" },
    () => null,
  );
  expect(file.version).toBe(6);
  const loaded = await readSessionFile(JSON.stringify(file));

  if (!("session" in loaded)) {
    throw new Error(loaded.problem);
  }
  const restored = restoredSession(loaded.session.content);
  expect(restored.parameters.dpb_s?.B).toBe(9);
  expect(restored.customBounds).toEqual({});
  // Version 3 is that of three bands, which an explicit DPB session is not.
  expect(
    await readSessionFile(JSON.stringify({ ...file, version: 3 })),
  ).toEqual({ problem: "invalid" });
});

test("S-only band weights are inputs in new files and 1, 1, 0, 0 in older ones", async () => {
  const state = session();
  state.selection = {
    ...state.selection,
    model: "dpb",
    parameterization: "explicit_potential_v1",
    bandConfiguration: "vb_cb",
    scattering: "acPhDis",
    fitMode: "dpb_s",
  };
  state.parameters = { dpb_s: { B: 3, G: 2, C: 0.5, D: 4 } };
  state.customBounds = {};
  const file = await sessionFile(
    state,
    { appVersion: "new", apiVersion: "new", saved: "2026-12-14" },
    () => null,
  );
  expect(file.content.sOnlyWeightInputs).toBe(true);
  const loaded = await readSessionFile(JSON.stringify(file));

  if (!("session" in loaded)) {
    throw new Error(loaded.problem);
  }
  expect(restoredSession(loaded.session.content).parameters.dpb_s).toEqual({
    B: 3,
    G: 2,
    C: 0.5,
    D: 4,
  });
  // An older file's S-only fit left them out, so it opens with the values it used.
  delete file.content.sOnlyWeightInputs;
  const old = restoredSession(file.content);
  expect(old.parameters.dpb_s).toEqual({ B: 1, G: 1, C: 0, D: 0 });
  expect(file.content.parameters.dpb_s).toEqual({ B: 3, G: 2, C: 0.5, D: 4 });
  // With ionized impurities S-only already used its B.
  file.content.selection = { ...file.content.selection, scattering: "ionized" };
  expect(restoredSession(file.content).parameters.dpb_s?.B).toBe(3);
  // Only the values the file has are reset; a missing one takes the mode's default as before.
  file.content.selection = { ...file.content.selection, scattering: "acPh" };
  file.content.parameters = { dpb_s: { B: 3, m1: 2 } };
  expect(restoredSession(file.content).parameters.dpb_s).toEqual({
    B: 1,
    m1: 2,
  });
  // Another model's session takes the scattering from DPB's saved settings.
  file.content.selection = { ...file.content.selection, model: "tpb" };
  file.content.savedModelSettings = {
    ...file.content.savedModelSettings,
    dpb: {
      fitMode: "dpb_s",
      scattering: "ionized",
      band1Degeneracy: 1,
      band2Degeneracy: 1,
    },
  };
  expect(restoredSession(file.content).parameters.dpb_s?.B).toBe(3);
});

test("three bands save with their bands, and reopen", async () => {
  const state = session();
  state.selection = {
    ...state.selection,
    model: "tpb",
    // DPB's own settings, kept for a way back.
    parameterization: "explicit_potential_v1",
    bandConfiguration: "vb_cb",
    bands: [
      { type: "vb", valleys: 2 },
      { type: "cb", valleys: 1 },
      { type: "vb", valleys: 6 },
    ],
    fitMode: "tpb_s",
    scattering: "acPh",
  };
  state.parameters = { dpb_s: { B: 9 } };
  state.savedModelSettings = {
    ...state.savedModelSettings,
    dpb: {
      fitMode: "dpb_s",
      scattering: "ionized",
      band1Degeneracy: 1,
      band2Degeneracy: 1,
    },
  };
  state.customBounds = {};
  // The fit of another model ends with a change of model.
  state.fit = { status: "idle" };
  const file = await sessionFile(
    state,
    { appVersion: "new", apiVersion: "new", saved: "2026-12-01" },
    () => null,
  );
  expect(file.version).toBe(6);
  expect(file.content.ionizedBInputs).toBe(true);
  const loaded = await readSessionFile(JSON.stringify(file));

  if (!("session" in loaded)) {
    throw new Error(loaded.problem);
  }
  const restored = restoredSession(loaded.session.content);
  expect(restored.selection.bands).toEqual(state.selection.bands);
  // The DPB inputs it keeps are this build's, so they come back as they were.
  expect(restored.parameters.dpb_s?.B).toBe(9);
  expect(restored.customBounds).toEqual({});

  const refused = async (edit: (copy: typeof file) => void) => {
    const copy = structuredClone(file);
    edit(copy);
    copy.checksum = await checksum(copy.content);

    return readSessionFile(JSON.stringify(copy));
  };
  // Another version, not three bands, a band with no valid count, or a fit of other bands.
  for (const edit of [
    (copy: typeof file) => {
      copy.version = 4;
    },
    (copy: typeof file) => {
      copy.version = 1;
      delete copy.content.ionizedBInputs;
      delete copy.content.selection.parameterization;
      delete copy.content.selection.bandConfiguration;
    },
    (copy: typeof file) => {
      copy.content.selection.bands = [{ type: "vb", valleys: 1 }];
    },
    (copy: typeof file) => {
      copy.content.selection.bands = [
        { type: "vb", valleys: 0 },
        { type: "cb", valleys: 1 },
        { type: "vb", valleys: 1 },
      ];
    },
    (copy: typeof file) => {
      // A three-band file from before the method was removed names the joint method only.
      (copy.content.selection as { algorithm?: string }).algorithm =
        "verified-sequential-v2";
    },
    (copy: typeof file) => {
      copy.content.fit = {
        request: {
          model: "tpb",
          parameterization: "band_composition_v1",
          bands: [
            { type: "cb", valleys: 2 },
            { type: "cb", valleys: 1 },
            { type: "vb", valleys: 6 },
          ],
        } as unknown as Schema<"FitApiRequest">,
        result: { algorithm: "joint-least-squares-v1" } as never,
      };
    },
  ]) {
    expect(await refused(edit)).toEqual({ problem: "invalid" });
  }
});

test("Kane + parabolic saves with one Kane band, and reopens", async () => {
  const state = session();
  state.selection = {
    ...state.selection,
    model: "kpb",
    parameterization: "explicit_potential_v1",
    bandConfiguration: "vb_cb",
    bands: [
      { type: "cb", valleys: 4, shape: "parabolic" },
      { type: "vb", valleys: 1, shape: "kane" },
    ],
    fitMode: "kpb_s",
    scattering: "acPh",
  };
  state.customBounds = {};
  state.fit = { status: "idle" };
  const file = await sessionFile(
    state,
    { appVersion: "new", apiVersion: "new", saved: "2026-12-11" },
    () => null,
  );
  expect(file.version).toBe(6);
  const loaded = await readSessionFile(JSON.stringify(file));

  if (!("session" in loaded)) {
    throw new Error(loaded.problem);
  }
  expect(restoredSession(loaded.session.content).selection.bands).toEqual(
    state.selection.bands,
  );
  // No Kane band, two Kane bands, or three bands are not Kane + parabolic.
  for (const bands of [
    [
      { type: "cb", valleys: 4, shape: "parabolic" },
      { type: "vb", valleys: 1, shape: "parabolic" },
    ],
    [
      { type: "cb", valleys: 4, shape: "kane" },
      { type: "vb", valleys: 1, shape: "kane" },
    ],
    [
      { type: "cb", valleys: 4, shape: "kane" },
      { type: "vb", valleys: 1 },
      { type: "vb", valleys: 1 },
    ],
  ] as const) {
    const copy = structuredClone(file);
    copy.content.selection.bands = bands.map((band) => ({ ...band }));
    copy.checksum = await checksum(copy.content);
    expect(await readSessionFile(JSON.stringify(copy))).toEqual({
      problem: "invalid",
    });
  }
});

test("a single Kane band fit by the engine saves and reopens", async () => {
  const state = session();
  state.selection = {
    ...state.selection,
    model: "skb",
    fitMode: "skb_s",
    scattering: "acPh",
  };
  state.customBounds = {};
  state.fit = { status: "idle" };
  const file = await sessionFile(
    state,
    { appVersion: "new", apiVersion: "new", saved: "2026-12-11" },
    () => null,
  );
  // The engine is SKB's method, so a fit by it is no reason to refuse the file.
  (file.content.selection as { algorithm?: string }).algorithm =
    "fit-engine-v1";
  file.checksum = await checksum(file.content);
  expect("session" in (await readSessionFile(JSON.stringify(file)))).toBe(true);
});

test.each([
  ["spb", "ionized"],
  ["spb", "dis"],
  ["dpb", "acPh"],
  ["dpb", "acPhDis"],
] as const)(
  "v2 restores DPB bounds with %s selected and %s scattering",
  async (model, scattering) => {
    const state = session();
    state.selection = {
      ...state.selection,
      model,
      scattering,
      fitMode: model === "dpb" ? "dpb_s_rho" : "spb_s",
      parameterization: "explicit_density_v1",
      bandConfiguration: "vb_cb",
      netElectronDensityPerM3: 1e24,
    };
    state.savedModelSettings = {
      dpb: {
        fitMode: "dpb_s_rho",
        scattering,
        band1Degeneracy: 1,
        band2Degeneracy: 1,
      },
    };
    state.parameters = { dpb_s: { B: 7 }, dpb_s_rho: { B: 1.03 } };
    state.customBounds = { dpb_s_rho_rh: { B: { lower: 0.97, upper: 1.03 } } };
    const file = await sessionFile(
      state,
      { appVersion: "old", apiVersion: "old", saved: "2026-11-20" },
      () => null,
    );
    file.version = 2;
    delete file.content.ionizedBInputs;
    file.content.fit = {
      result: RESULT,
      request: {
        ...REQUEST,
        fit_mode: "dpb_s",
        bounds: { B: { lower: 3, upper: 4 } },
      },
    };
    file.checksum = await checksum(file.content);
    const loaded = await readSessionFile(JSON.stringify(file));

    if (!("session" in loaded)) {
      throw new Error(loaded.problem);
    }
    const restored = restoredSession(loaded.session.content);
    expect(restored.parameters.dpb_s?.B).toBe(scattering === "acPhDis" ? 7 : 1);
    expect(restored.parameters.dpb_s_rho?.B).toBe(1.03);
    expect(restored.customBounds.dpb_s_rho?.B).toEqual({
      lower: 0.9,
      upper: 1.1,
    });
    expect(restored.customBounds.dpb_s_rho_rh?.B).toEqual({
      lower: 0.97,
      upper: 1.03,
    });
    expect(restored.request).toEqual(file.content.fit.request);
    const inconsistent = { ...file, version: 4 };
    expect(await readSessionFile(JSON.stringify(inconsistent))).toEqual({
      problem: "invalid",
    });
  },
);

test.each([undefined, "explicit_fermi_v1"] as const)(
  "historical mixed sessions retain transport drafts with %s parameterization",
  async (parameterization) => {
    const state = session();
    state.selection = {
      ...state.selection,
      model: "dpb",
      fitMode: "dpb_s",
      scattering: "acPhDis",
      ...(parameterization === undefined ? {} : { parameterization }),
    };
    state.parameters = {
      dpb_s: { B: 7 },
      dpb_s_rho: { A: 20, B: 9, C: 3, D: 4 },
    };
    state.customBounds = { dpb_s_rho: { C: { lower: 2, upper: 5 } } };
    state.held = { dpb_s_rho: ["C", "D"] };
    const file = await sessionFile(
      state,
      { appVersion: "old", apiVersion: "old", saved: "2026-11-20" },
      () => null,
    );
    delete file.content.ionizedBInputs;
    const restored = restoredSession(file.content);
    expect(restored.selection.scattering).toBe("acPhDis");
    expect(restored.parameters).toEqual(state.parameters);
    expect(restored.customBounds.dpb_s_rho?.C).toEqual({ lower: 2, upper: 5 });

    if (parameterization !== undefined) {
      expect(restored.customBounds.dpb_s_rho?.B).toEqual({
        lower: 0.9,
        upper: 1.1,
      });
    }
    expect(restored.held).toEqual(state.held);
  },
);

test("a file from the removed legacy method opens with its values and without its fit", async () => {
  const file = await sessionFile(session(), VERSIONS, () => REQUEST);
  const content = {
    ...file.content,
    selection: {
      ...file.content.selection,
      ...({ algorithm: "legacy-sequential-v1" } as object),
    },
    fit: {
      request: REQUEST,
      result: {
        ...RESULT,
        ...({ algorithm: "legacy-sequential-v1" } as object),
      },
    },
  };
  const restored = restoredSession(content);
  expect(restored.result).toBeNull();
  expect(restored.request).toBeNull();
  expect("algorithm" in restored.selection).toBe(false);
  expect(restored.parameters).toEqual(file.content.parameters);
});

test.each([
  ["joint-least-squares-v1", "converged"],
  ["fit-engine-v1", "budget_reached"],
] as const)(
  "a three-band fit by %s reopens with its result (%s)",
  async (algorithm, status) => {
    const state = session();
    const bands = [
      { type: "vb", valleys: 2 },
      { type: "cb", valleys: 1 },
      { type: "vb", valleys: 6 },
    ] as const;
    state.selection = {
      ...state.selection,
      model: "tpb",
      bands: [...bands],
      fitMode: "tpb_s",
      scattering: "acPh",
    };
    state.fit = { status: "idle" };
    const file = await sessionFile(state, VERSIONS, () => null);
    const copy = structuredClone(file);
    copy.content.fit = {
      request: {
        ...REQUEST,
        model: "tpb",
        parameterization: "band_composition_v1",
        bands: [...bands],
      } as unknown as Schema<"FitApiRequest">,
      result: { ...RESULT, algorithm, status },
    };
    copy.checksum = await checksum(copy.content);
    const loaded = await readSessionFile(JSON.stringify(copy));

    if (!("session" in loaded)) {
      throw new Error(loaded.problem);
    }
    expect(restoredSession(loaded.session.content).result?.status).toBe(status);
  },
);

test.each([
  ["spb", "fit-engine-v1", true],
  ["spb", "joint-least-squares-v1", false],
] as const)(
  "an %s file whose fit used %s opens: %s",
  async (model, algorithm, opens) => {
    const state = session();
    state.selection = { ...state.selection, model, fitMode: "spb_s" };
    const file = await sessionFile(state, VERSIONS, () => REQUEST);
    const copy = structuredClone(file);
    copy.content.fit = {
      request: { ...REQUEST, model, fit_mode: "spb_s" },
      result: { ...RESULT, algorithm, status: "not_determined" },
    };
    copy.checksum = await checksum(copy.content);
    const loaded = await readSessionFile(JSON.stringify(copy));
    expect("session" in loaded).toBe(opens);

    if ("session" in loaded) {
      expect(restoredSession(loaded.session.content).result?.algorithm).toBe(
        algorithm,
      );
    }
  },
);

test("an explicit DPB file whose fit used the engine opens", async () => {
  const state = session();
  state.selection = {
    ...state.selection,
    model: "dpb",
    fitMode: "dpb_s_rho",
    parameterization: "explicit_density_v1",
    bandConfiguration: "vb_cb",
    netElectronDensityPerM3: 1e24,
  };
  const file = await sessionFile(state, VERSIONS, () => REQUEST);
  const copy = structuredClone(file);
  copy.content.fit = {
    request: REQUEST,
    result: { ...RESULT, algorithm: "fit-engine-v1" },
  };
  copy.checksum = await checksum(copy.content);
  const loaded = await readSessionFile(JSON.stringify(copy));

  if (!("session" in loaded)) {
    throw new Error(loaded.problem);
  }
  expect(restoredSession(loaded.session.content).result?.algorithm).toBe(
    "fit-engine-v1",
  );
});

test.each(["joint-least-squares-v1", "fit-engine-v1"] as const)(
  "a legacy two-band file whose fit used %s is refused",
  async (algorithm) => {
    const file = await sessionFile(session(), VERSIONS, () => REQUEST);
    delete file.content.selection.parameterization;
    delete file.content.selection.bandConfiguration;
    const copy = await asVersion(file, 1);
    copy.content.fit = {
      request: REQUEST,
      result: { ...RESULT, algorithm },
    };
    copy.checksum = await checksum(copy.content);
    expect(await readSessionFile(JSON.stringify(copy))).toEqual({
      problem: "invalid",
    });
  },
);
