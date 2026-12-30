// @vitest-environment node
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { FERMI_ENERGY_MODELS } from "@e2e/support/models";
import { apiClient, ApiError, type Schema } from "@shared/api";

import {
  SESSION_VERSION,
  type SessionFile,
  sessionFile,
} from "../model/session-file";
import {
  createSessionStore,
  type FitRun,
  type SessionState,
} from "../model/store";
import { withoutFermiEnergies } from "./fermi-energy";

const answered = (data: unknown) =>
  Promise.resolve({ data, response: new Response() }) as never;

type Point = Schema<"FermiEnergyPoint">;

/** μ is E_F less 5 K, with half its error; above 1000 K the band is empty. Only SPB has bounds. */
const converted = ({ model, parameters, bounds }: Point) => {
  const level = parameters.fermi_energy ?? Number.NaN;

  if (level > 1000) {
    throw new ApiError(422, "no_chemical_potential", "no carriers");
  }

  return {
    mu_300_k: level - 5,
    ...(model === "spb" && {
      mu_300_k_per_fermi_energy: 0.5,
      ...(bounds && {
        bounds: { lower: bounds.lower - 5, upper: bounds.upper - 5 },
      }),
    }),
  };
};

const THREE: Schema<"ModelResponse">[] = [
  {
    id: "tpb",
    fit_modes: [
      {
        id: "tpb_s",
        parameters: [{ name: "fermi_energy", core_range: { default: -100 } }],
      },
    ],
  } as unknown as Schema<"ModelResponse">,
];

const posts = () => vi.mocked(apiClient.POST).mock.calls;

beforeEach(() => {
  vi.spyOn(apiClient, "GET").mockImplementation(((
    _: string,
    options: { params: { query: { parameterization: string } } },
  ) =>
    answered(
      options.params.query.parameterization === "band_composition_v1"
        ? { models: THREE }
        : FERMI_ENERGY_MODELS,
    )) as never);
  vi.spyOn(apiClient, "POST").mockImplementation(((
    _: string,
    { body }: { body: Point },
  ) => {
    try {
      return answered(converted(body));
    } catch (error) {
      return Promise.reject(error as Error);
    }
  }) as never);
});
afterEach(() => {
  vi.restoreAllMocks();
});

const RESULT: Schema<"FitResponse"> = {
  parameters: { fermi_energy: 200, band_mass: 1.5 },
  status: "converged",
  core_version: "0.3.0",
  algorithm: "fit-engine-v1",
  parameter_errors: { fermi_energy: 12, band_mass: 0.1 },
  parameter_status: { fermi_energy: "estimated", band_mass: "estimated" },
  at_bounds: ["fermi_energy"],
  known_issues: [],
  held: ["fermi_energy"],
};

const REQUEST: Schema<"FitApiRequest"> = {
  model: "spb",
  fit_mode: "spb_s",
  start: { band_mass: 1, fermi_energy: 100 },
  bounds: { fermi_energy: { lower: 0, upper: 500 } },
  held: ["fermi_energy", "band_mass"],
  min_temperature_k: 50,
  max_temperature_k: 800,
  measurements: { seebeck: { temperature_k: [100], values: [1e-4] } },
};

/** An SPB session with everything a file can hold of E_F. */
const spb = (): SessionState => {
  const store = createSessionStore();
  const { selection, interpolation } = store.getState();
  const spbSelection = {
    ...selection,
    model: "spb",
    fitMode: "spb_s",
    scattering: "acPh",
    minTemperatureK: 50,
    maxTemperatureK: 800,
  };
  store.setState({
    selection: spbSelection,
    parameters: { spb_s: { band_mass: 1.5, fermi_energy: 200 } },
    customBounds: { spb_s: { fermi_energy: { lower: 0, upper: 500 } } },
    held: { spb_s: ["fermi_energy"] },
    fit: { status: "done", result: RESULT },
    fitStartValues: { band_mass: 1, fermi_energy: 100 },
    runs: [
      {
        number: 1,
        finishedAt: "2026-12-13T10:01:00.000Z",
        selection: spbSelection,
        parameters: { band_mass: 1.5, fermi_energy: 200 },
        start: { band_mass: 1, fermi_energy: 100 },
        customBounds: { fermi_energy: { lower: 0, upper: 500 } },
        held: ["fermi_energy"],
        data: {},
        interpolation,
        result: RESULT,
      } satisfies FitRun,
    ],
  });

  return store.getState();
};

const oldFile = async (
  state: SessionState,
  version: SessionFile["version"] = 4,
): Promise<SessionFile> => ({
  ...(await sessionFile(
    state,
    { appVersion: "old", apiVersion: null, saved: "2026-12-20T00:00:00Z" },
    () => REQUEST,
  )),
  version,
});

test("SPB takes μ, its bounds and its error; E_F stays as the level at 0 K the fit found", async () => {
  const file = await oldFile(spb(), 1);
  const before = JSON.stringify(file);
  const { content, notes } = await withoutFermiEnergies(file);

  expect(JSON.stringify(file)).toBe(before);
  expect(content.parameters.spb_s).toEqual({ band_mass: 1.5, mu_300_k: 195 });
  expect(content.customBounds.spb_s).toEqual({
    mu_300_k: { lower: -5, upper: 495 },
  });
  expect(content.held.spb_s).toEqual(["mu_300_k"]);
  expect(content.fitStart.values).toEqual({ band_mass: 1, mu_300_k: 95 });
  expect(content.fit?.request).toMatchObject({
    start: { band_mass: 1, mu_300_k: 95 },
    bounds: { mu_300_k: { lower: -5, upper: 495 } },
    // In the order a request of today has, so that the fit is not taken for another one.
    held: ["band_mass", "mu_300_k"],
  });
  const result = {
    parameters: { mu_300_k: 195, band_mass: 1.5 },
    derived_mu_0_k: 200,
    parameter_errors: { mu_300_k: 6, derived_mu_0_k: 12, band_mass: 0.1 },
    parameter_status: { mu_300_k: "estimated", band_mass: "estimated" },
    at_bounds: ["mu_300_k"],
    held: ["mu_300_k"],
  };
  expect(content.fit?.result).toMatchObject(result);
  expect(content.runs?.[0]).toMatchObject({
    parameters: { band_mass: 1.5, mu_300_k: 195 },
    start: { band_mass: 1, mu_300_k: 95 },
    customBounds: { mu_300_k: { lower: -5, upper: 495 } },
    held: ["mu_300_k"],
    result,
  });
  // One band follows μ as it followed E_F, so there is nothing to warn of.
  expect(notes).toEqual({ held: [], bounds: [], empty: [] });
  // Only the settings' point and the fit's start are asked for, and each once per bounds.
  expect(new Set(posts().map((call) => JSON.stringify(call))).size).toBe(
    posts().length,
  );
  // Nothing of E_F is left but the source.
  const { fermiEnergySource, ...selection } = content.selection;
  expect(JSON.stringify({ ...content, selection })).not.toContain(
    '"fermi_energy"',
  );
  expect(JSON.parse(fermiEnergySource ?? "null")).toMatchObject({
    version: 1,
    parameters: { spb_s: { fermi_energy: 200 } },
    fit: {
      parameters: { fermi_energy: 200 },
      parameter_errors: { fermi_energy: 12 },
    },
    runs: [{ parameters: { fermi_energy: 200 } }],
  });
});

test("three bands keep the curves, lose their bounds of E_F, and say that the hold is another", async () => {
  const state = spb();
  state.selection = {
    ...state.selection,
    model: "tpb",
    fitMode: "tpb_s",
    bands: [
      { type: "vb", valleys: 1 },
      { type: "cb", valleys: 1 },
      { type: "vb", valleys: 1 },
    ],
  };
  state.parameters = { tpb_s: { fermi_energy: -40, "b1.mass_me": 1 } };
  state.customBounds = {
    tpb_s: {
      fermi_energy: { lower: -500, upper: 0 },
      "b1.mass_me": { lower: 0.5, upper: 2 },
    },
  };
  state.held = { tpb_s: ["fermi_energy"] };
  state.fit = { status: "idle" };
  state.runs = [];
  const { content, notes } = await withoutFermiEnergies(
    await oldFile(state, 3),
  );

  expect(content.parameters.tpb_s).toEqual({ mu_300_k: -45, "b1.mass_me": 1 });
  expect(content.customBounds.tpb_s).toEqual({
    "b1.mass_me": { lower: 0.5, upper: 2 },
  });
  expect(content.held.tpb_s).toEqual(["mu_300_k"]);
  expect(notes).toEqual({ held: ["tpb"], bounds: ["tpb"], empty: [] });
  expect(posts()[0]?.[1]).toMatchObject({
    body: { parameterization: "band_composition_v1", bands: [{}, {}, {}] },
  });
});

test("a fit of three bands shows no bound of μ that it did not have", async () => {
  const state = spb();
  Object.assign(state, {
    selection: {
      ...state.selection,
      model: "tpb",
      fitMode: "tpb_s",
      bands: [
        { type: "vb", valleys: 1 },
        { type: "cb", valleys: 1 },
        { type: "vb", valleys: 1 },
      ],
    },
    parameters: { tpb_s: { fermi_energy: 500 } },
    customBounds: {},
    held: {},
    runs: [],
  });
  const file = await oldFile(state, 3);
  const bounds = {
    fermi_energy: { lower: 0, upper: 500 },
    "b1.mass_me": { lower: 0.5, upper: 2 },
  };
  file.content.fit = {
    request: { ...REQUEST, model: "tpb", fit_mode: "tpb_s", held: [], bounds },
    result: {
      ...RESULT,
      parameters: { fermi_energy: 500 },
      parameter_status: { fermi_energy: "at_bound" },
      held: [],
      accepted: { bounds },
    },
  };
  const { content } = await withoutFermiEnergies(file);

  expect(content.fit?.result).toMatchObject({
    parameters: { mu_300_k: 495 },
    derived_mu_0_k: 500,
    at_bounds: [],
    parameter_status: { mu_300_k: "not_assessed" },
    accepted: { bounds: { "b1.mass_me": { lower: 0.5, upper: 2 } } },
  });
  expect(content.fit?.result.accepted?.bounds).not.toHaveProperty("mu_300_k");
});

test("bounds of E_F in explicit DPB were those of μ, so they stay where they hold it", async () => {
  const converting = async (fermi_energy: number) => {
    const state = spb();
    Object.assign(state, {
      selection: {
        ...state.selection,
        model: "dpb",
        fitMode: "dpb_s",
        parameterization: "explicit_fermi_v1",
        bandConfiguration: "vb_cb",
      },
      parameters: { dpb_s: { fermi_energy } },
      customBounds: { dpb_s: { fermi_energy: { lower: 0, upper: 500 } } },
      held: {},
      fit: { status: "idle" },
      runs: [],
    });

    return withoutFermiEnergies(await oldFile(state));
  };
  const inside = await converting(200);
  expect(inside.content.customBounds.dpb_s).toEqual({
    mu_300_k: { lower: 0, upper: 500 },
  });
  expect(inside.notes?.bounds).toEqual([]);
  // μ is 5 K below E_F, so below the bounds.
  const outside = await converting(2);
  expect(outside.content.customBounds.dpb_s).toEqual({});
  expect(outside.notes?.bounds).toEqual(["dpb"]);
});

test("a session that left E_F at its default takes the μ of that default", async () => {
  const state = spb();
  Object.assign(state, {
    parameters: {},
    customBounds: {},
    held: {},
    fit: { status: "idle" },
    runs: [],
  });
  const { content } = await withoutFermiEnergies(await oldFile(state));
  const [mode] = (FERMI_ENERGY_MODELS.models as Schema<"ModelResponse">[])
    .flatMap(({ fit_modes }) => fit_modes)
    .filter(({ id }) => id === "spb_s");
  const start = mode?.parameters.find(({ name }) => name === "fermi_energy")
    ?.core_range.default;

  expect(content.parameters.spb_s).toEqual({ mu_300_k: (start ?? 0) - 5 });
  // It was no choice of the user, so the next estimate may replace it.
  expect(content.guessedParameters?.spb_s).toEqual(content.parameters.spb_s);
});

test("a band that E_F left without carriers has no μ, and the note says so", async () => {
  const state = spb();
  Object.assign(state, {
    parameters: { spb_s: { band_mass: 1.5, fermi_energy: 5000 } },
    fit: { status: "idle" },
    runs: [],
  });
  const { content, notes } = await withoutFermiEnergies(await oldFile(state));

  expect(content.parameters.spb_s).toEqual({ band_mass: 1.5 });
  expect(content.customBounds.spb_s).toEqual({});
  expect(notes?.empty).toEqual(["spb"]);
});

test("no answer from the server is an error, not a session without its level", async () => {
  vi.mocked(apiClient.POST).mockRejectedValue(new TypeError("fetch failed"));
  await expect(withoutFermiEnergies(await oldFile(spb()))).rejects.toThrow(
    "fetch failed",
  );
});

/** DPB filled by μ, as version 5 wrote it, with `bounds` in the request of its fit. */
const potentialFile = async (
  customBounds: SessionState["customBounds"],
): Promise<SessionFile> => {
  const state = spb();
  Object.assign(state, {
    selection: {
      ...state.selection,
      model: "dpb",
      fitMode: "dpb_s",
      parameterization: "explicit_potential_v1",
      bandConfiguration: "vb_cb",
    },
    parameters: { dpb_s: { mu_300_k: -60 } },
    customBounds,
    held: {},
    runs: [],
    fitStartValues: { mu_300_k: -61 },
  });
  const file = await oldFile(state, 5);
  file.content.fit = {
    request: {
      ...REQUEST,
      model: "dpb",
      fit_mode: "dpb_s",
      parameterization: "explicit_potential_v1",
      start: { mu_300_k: -61 },
      bounds: { mu_300_k: { lower: -34813, upper: 34813 } },
      held: [],
    },
    result: { ...RESULT, parameters: { mu_300_k: -60 } },
  };

  return file;
};

test("version 5 already has μ: only the old default bounds go from its fit's request", async () => {
  const { content, notes } = await withoutFermiEnergies(
    await potentialFile({}),
  );
  expect(content.parameters.dpb_s).toEqual({ mu_300_k: -60 });
  expect(content.fit?.request?.start).toEqual({ mu_300_k: -61 });
  expect(content.fit?.request?.bounds).toEqual({});
  expect(content.selection).not.toHaveProperty("fermiEnergySource");
  expect(notes).toBeNull();
  expect(posts()).toEqual([]);

  const chosen = { lower: -400, upper: 400 };
  const own = await withoutFermiEnergies(
    await potentialFile({ dpb_s: { mu_300_k: chosen } }),
  );
  expect(own.content.fit?.request?.bounds).toEqual({ mu_300_k: chosen });
});

test("a file of today is taken as it is, and asks the server nothing", async () => {
  const file = await oldFile(spb(), SESSION_VERSION);
  const { content, notes } = await withoutFermiEnergies(file);
  expect(content).toBe(file.content);
  expect(notes).toBeNull();
  expect(vi.mocked(apiClient.GET)).not.toHaveBeenCalled();
});
