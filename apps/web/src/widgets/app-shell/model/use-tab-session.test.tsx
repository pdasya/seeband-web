// @vitest-environment jsdom
import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import {
  createSessionStore,
  sessionFile,
  type SessionState,
  useSessionStore,
} from "@entities/session";
import { apiClient, createQueryClient, type Schema } from "@shared/api";

import { useTabSession } from "./use-tab-session";

const answered = (data: unknown) =>
  Promise.resolve({ data, response: new Response() }) as never;

const MODELS = {
  models: [
    {
      id: "spb",
      fit_modes: [
        {
          id: "spb_s",
          parameters: ["band_mass", "fermi_energy"].map((name) => ({
            name,
            core_range: { default: 1 },
          })),
        },
      ],
    },
  ],
};

const REQUEST: Schema<"FitApiRequest"> = {
  model: "spb",
  fit_mode: "spb_s",
  start: { band_mass: 1, fermi_energy: 100 },
  bounds: { fermi_energy: { lower: 0, upper: 500 } },
  held: [],
  min_temperature_k: 50,
  max_temperature_k: 800,
  measurements: { seebeck: { temperature_k: [100], values: [1e-4] } },
};

const RESULT: Schema<"FitResponse"> = {
  parameters: { fermi_energy: 200, band_mass: 1.5 },
  status: "converged",
  core_version: "0.3.0",
  algorithm: "fit-engine-v1",
  parameter_errors: {},
  at_bounds: [],
  known_issues: [],
  parameter_status: {},
  held: [],
};

const original = useSessionStore.getState();

/** The copy that a tab of the last version left, whose restored fit still stands. */
const oldCopy = async (): Promise<string> => {
  const { selection } = createSessionStore().getState();
  const state: SessionState = {
    ...createSessionStore().getState(),
    selection: {
      ...selection,
      model: "spb",
      fitMode: "spb_s",
      scattering: "acPh",
      minTemperatureK: 50,
      maxTemperatureK: 800,
    },
    parameters: { spb_s: { band_mass: 1.5, fermi_energy: 200 } },
    fit: { status: "done", result: RESULT },
    fitStartValues: { band_mass: 1, fermi_energy: 100 },
  };
  const file = await sessionFile(
    state,
    { appVersion: "old", apiVersion: null, saved: "2026-12-20T00:00:00Z" },
    () => REQUEST,
  );

  return JSON.stringify({
    file: JSON.stringify({ ...file, version: 4 }),
    restored: {
      saved: "2026-12-19T00:00:00Z",
      appVersion: "older",
      fitCoreVersion: "0.3.0",
      serverCoreVersion: "0.3.0",
      request: REQUEST,
      stale: false,
    },
    restoredFitStands: true,
  });
};

const wrapper = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={createQueryClient()}>
    {children}
  </QueryClientProvider>
);

beforeEach(async () => {
  sessionStorage.setItem("seeband:tab-session", await oldCopy());
  vi.spyOn(apiClient, "GET").mockImplementation((() =>
    answered(MODELS)) as never);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  sessionStorage.clear();
  useSessionStore.setState(original, true);
});

const converts = () =>
  vi.spyOn(apiClient, "POST").mockImplementation(((
    _: string,
    { body }: { body: Schema<"FermiEnergyPoint"> },
  ) =>
    answered({
      mu_300_k: (body.parameters.fermi_energy ?? 0) - 5,
      mu_300_k_per_fermi_energy: 1,
    })) as never);

test("a tab's copy with E_F comes back in μ, the request of its fit too", async () => {
  converts();
  renderHook(useTabSession, { wrapper });
  await waitFor(() => {
    expect(useSessionStore.getState().restored).not.toBeNull();
  });
  const { restored, fit } = useSessionStore.getState();

  expect(restored?.appVersion).toBe("older");
  expect(restored?.request?.start).toEqual({ band_mass: 1, mu_300_k: 95 });
  expect(JSON.stringify(restored)).not.toContain('"fermi_energy"');
  // The fit on screen is still the restored one.
  expect(fit.status === "done" && fit.result).toBe(restored?.result);
});

test("a server that did not answer is asked again, and the copy waits meanwhile", async () => {
  vi.useFakeTimers();
  const post = vi
    .spyOn(apiClient, "POST")
    .mockRejectedValue(new TypeError("fetch failed"));
  renderHook(useTabSession, { wrapper });
  await act(() => vi.advanceTimersByTimeAsync(1_000));
  expect(post).toHaveBeenCalled();
  expect(useSessionStore.getState().restored).toBeNull();
  expect(sessionStorage.getItem("seeband:tab-session")).toContain("older");

  converts();
  await act(() => vi.advanceTimersByTimeAsync(2_000));
  expect(useSessionStore.getState().restored?.request?.start).toHaveProperty(
    "mu_300_k",
  );
});
