// @vitest-environment node
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import { MODELS } from "../../e2e/support/models";

import { apiClient } from "@/api/client";
import {
  guessModel,
  isNewLoad,
  runGuess,
  startRequest,
} from "@/model/guessRun";
import type { ModelDescription } from "@/model/selection";
import {
  currentGuess,
  useSessionStore,
  type Measurement,
  type SessionData,
} from "@/session/store";

const models = MODELS.models as ModelDescription[];

const rows = (...values: number[]) =>
  ({
    temperature_k: values.map((_, index) => 300 + 50 * index),
    values,
    points: values.length,
  }) as unknown as Measurement;

const entry = (measurement: Measurement) =>
  ({ measurement, extrapolated: false }) as unknown as SessionData;

describe("guessModel", () => {
  test("is any selected model but legacy DPB and TPB", () => {
    expect(guessModel(models, "spb")?.id).toBe("spb");
    expect(guessModel(models, "tpb")).toBeUndefined();
    expect(
      guessModel(models, "dpb", { model: "dpb" } as never),
    ).toBeUndefined();
    expect(
      guessModel(models, "dpb", {
        model: "dpb",
        parameterization: "explicit_fermi_v1",
      } as never)?.id,
    ).toBe("dpb");
    expect(guessModel(undefined)).toBeUndefined();
  });
});

describe("isNewLoad", () => {
  beforeEach(() => {
    isNewLoad(undefined, "x");
  });

  test("a new file is, the same rows again are not", () => {
    const first = rows(1, 2);
    expect(isNewLoad(first, "x")).toBe(true);
    expect(isNewLoad(first, "x")).toBe(false);
    expect(isNewLoad(rows(1, 2), "x")).toBe(false);
    expect(isNewLoad(rows(1, 3), "x")).toBe(true);
  });

  test("the same file loaded after removing the last is", () => {
    expect(isNewLoad(rows(1), "x")).toBe(true);
    expect(isNewLoad(undefined, "x")).toBe(false);
    expect(isNewLoad(rows(1), "x")).toBe(true);
  });
});

describe("runGuess", () => {
  const spb = guessModel(models, "spb") as ModelDescription;
  const state = () => useSessionStore.getState();
  const S = rows(-1e-4, -1.2e-4, -1.4e-4, -1.5e-4, -1.6e-4);
  const ANSWER = {
    values: { band_mass: 1.01, fermi_energy: 420.0 },
    source: "prefit",
    carrier_type: "n",
    carrier_type_from_s: true,
    chi2: 3.0,
    chi2_given: 3000.0,
  };

  beforeEach(() => {
    useSessionStore.setState(useSessionStore.getInitialState(), true);
    state().setSelection({
      model: "spb",
      fitMode: "spb_s",
      scattering: "acPh",
      minTemperatureK: 300,
      maxTemperatureK: 600,
    });
    useSessionStore.setState({ data: { seebeck: entry(S) } as never });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  test("sends the fit request of the data in range and applies the answer", async () => {
    const post = vi
      .spyOn(apiClient, "postStart")
      .mockResolvedValue(ANSWER as never);

    await runGuess(spb, models, S);

    const request = post.mock.calls[0]?.[0];
    expect(request).toMatchObject({
      model: "spb",
      fit_mode: "spb_s",
      algorithm: "fit-engine-v1",
      min_temperature_k: 300,
      max_temperature_k: 600,
    });
    expect(state().parameters.spb_s?.fermi_energy).toBe(420);
    expect(currentGuess(state())?.kind).toBe("applied");
  });

  test("an answer that keeps the start it was sent changes no mode", async () => {
    vi.spyOn(apiClient, "postStart").mockResolvedValue({
      ...ANSWER,
      source: "given",
    } as never);

    await runGuess(spb, models, S);

    expect(state().parameters.spb_s?.fermi_energy).toBeUndefined();
    expect(currentGuess(state())?.kind).toBe("unchanged");
  });

  test("a Hall sign against S says which sign R_H has, by the carrier type", async () => {
    vi.spyOn(apiClient, "postStart").mockResolvedValue({
      ...ANSWER,
      hall_sign_conflict: true,
    } as never);

    await runGuess(spb, models, S);

    expect(currentGuess(state())?.warnings).toEqual(["hall_positive_on_n"]);
  });

  test("the sign of a fixed one-band mass follows the answer, its size stays", async () => {
    state().setParameter("spb_s", "band_mass", 2.5);
    vi.spyOn(apiClient, "postStart").mockResolvedValue({
      ...ANSWER,
      values: { band_mass: -2.5, fermi_energy: -300 },
    } as never);

    await runGuess(spb, models, S, "requested");

    expect(state().parameters.spb_s?.band_mass).toBe(-2.5);
  });

  test("an automatic estimate holds what the user set and leaves it", async () => {
    state().setParameter("spb_s", "fermi_energy", 777);
    const post = vi
      .spyOn(apiClient, "postStart")
      .mockResolvedValue(ANSWER as never);

    await runGuess(spb, models, S, "automatic");

    expect(post).not.toHaveBeenCalled();
    expect(state().parameters.spb_s?.fermi_energy).toBe(777);
  });

  test("a requested estimate replaces what the user set, but not what is held", async () => {
    state().setSelection({ fitMode: "spb_s_rho_rh" });
    useSessionStore.setState({
      data: {
        seebeck: entry(S),
        resistivity: entry(rows(1e-5, 1.1e-5, 1.2e-5, 1.3e-5, 1.4e-5)),
        hall: entry(rows(-1e-7, -1e-7, -1e-7, -1e-7, -1e-7)),
      } as never,
    });
    state().setParameter("spb_s_rho_rh", "A", 5);
    state().setHeld("spb_s_rho_rh", "A", true);
    const post = vi.spyOn(apiClient, "postStart").mockResolvedValue({
      ...ANSWER,
      values: { band_mass: 1.4, fermi_energy: 420, A: 9e4 },
    } as never);

    await runGuess(spb, models, S, "requested");

    expect(post.mock.calls[0]?.[0].held).toEqual(["A"]);
    expect(state().parameters.spb_s_rho_rh?.A).toBe(5);
    expect(state().parameters.spb_s_rho_rh?.band_mass).toBe(1.4);
  });

  test("an answer to data the user has since replaced is dropped", async () => {
    let answer: (value: unknown) => void = () => undefined;
    vi.spyOn(apiClient, "postStart").mockReturnValue(
      new Promise((resolve) => {
        answer = resolve;
      }) as never,
    );
    const run = runGuess(spb, models, S);
    expect(state().guessPending).toBe(true);
    useSessionStore.setState({
      data: { seebeck: entry(rows(1e-4, 2e-4, 3e-4)) } as never,
    });
    answer(ANSWER);
    await run;
    expect(state().guessPending).toBe(false);
    expect(state().parameters.spb_s?.fermi_energy).toBeUndefined();
  });
});

describe("startRequest", () => {
  test("uses the model's mode that the loaded data allow while the rest is still to come", () => {
    useSessionStore.setState(useSessionStore.getInitialState(), true);
    const S = rows(-1e-4, -1.2e-4, -1.4e-4);
    useSessionStore.getState().setSelection({
      model: "spb",
      fitMode: "spb_s_rho_rh",
      scattering: "acPh",
      minTemperatureK: 300,
      maxTemperatureK: 600,
    });
    useSessionStore.setState({ data: { seebeck: entry(S) } as never });
    expect(
      startRequest(useSessionStore.getState(), models, "requested")?.fit_mode,
    ).toBe("spb_s");
  });

  test("a value typed in the mode on screen counts in the mode it falls back to", () => {
    useSessionStore.setState(useSessionStore.getInitialState(), true);
    const S = rows(-1e-4, -1.2e-4, -1.4e-4);
    useSessionStore.getState().setSelection({
      model: "spb",
      fitMode: "spb_s_rho_rh",
      scattering: "acPh",
      minTemperatureK: 300,
      maxTemperatureK: 600,
    });
    useSessionStore.setState({ data: { seebeck: entry(S) } as never });
    useSessionStore
      .getState()
      .setParameter("spb_s_rho_rh", "fermi_energy", 777);
    const state = useSessionStore.getState();
    expect(startRequest(state, models, "requested")?.start.fermi_energy).toBe(
      777,
    );
    // E_F is all S fits with one band, so held there leaves nothing to estimate.
    expect(startRequest(state, models, "automatic")).toBeNull();
  });

  test("gives nothing without S", () => {
    useSessionStore.setState(useSessionStore.getInitialState(), true);
    useSessionStore.getState().setSelection({
      model: "spb",
      fitMode: "spb_s",
      minTemperatureK: 300,
      maxTemperatureK: 600,
    });
    expect(
      startRequest(useSessionStore.getState(), models, "requested"),
    ).toBeNull();
  });
});
