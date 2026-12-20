// @vitest-environment jsdom
import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { createQueryClient } from "@shared/api";

import { useSessionStore } from "../model/store";
import { useModels } from "./use-models";

const original = useSessionStore.getState();
afterEach(() => {
  cleanup();
  useSessionStore.setState(original, true);
  vi.unstubAllGlobals();
});

const Catalog = () => {
  const { data } = useModels();

  return <output>{data?.models[0]?.name}</output>;
};

test("new sessions request Fermi metadata and restored density sessions request historical metadata", async () => {
  const requests: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      requests.push(url);
      const density = url.includes("explicit_density_v1");

      return new Response(
        JSON.stringify({
          models: [
            {
              id: "dpb",
              name: density ? "Historical density" : "Fermi energy",
            },
          ],
        }),
        {
          headers: { "content-type": "application/json" },
        },
      );
    }),
  );
  const client = createQueryClient();
  render(
    <QueryClientProvider client={client}>
      <Catalog />
    </QueryClientProvider>,
  );
  await waitFor(() => expect(screen.getByText("Fermi energy")).toBeTruthy());
  // Three bands are listed only with their own parameterization, so their list comes too.
  expect(requests.sort()).toEqual([
    "/api/models?parameterization=band_composition_v1",
    "/api/models?parameterization=explicit_fermi_v1",
  ]);
  act(() =>
    useSessionStore.getState().setSelection({
      model: "dpb",
      parameterization: "explicit_density_v1",
      bandConfiguration: "cb_cb",
      netElectronDensityPerM3: 2e24,
    }),
  );
  await waitFor(() =>
    expect(screen.getByText("Historical density")).toBeTruthy(),
  );
  expect(requests).toContain(
    "/api/models?parameterization=explicit_density_v1",
  );
  expect(useSessionStore.getState().selection.netElectronDensityPerM3).toBe(
    2e24,
  );
  client.clear();
});

test("a selection of three bands waits for their list, so it never meets one without them", async () => {
  let answer: (() => void) | undefined;
  const composition = new Promise<void>((resolve) => {
    answer = resolve;
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      const three = url.includes("band_composition_v1");

      if (three) await composition;

      return new Response(
        JSON.stringify({
          models: [
            { id: three ? "tpb" : "dpb", name: three ? "Three" : "Two" },
          ],
        }),
        { headers: { "content-type": "application/json" } },
      );
    }),
  );
  act(() => useSessionStore.getState().setSelection({ model: "tpb" }));
  const Names = () => {
    const { data, isPending } = useModels();

    return (
      <output>
        {isPending ? "pending" : data?.models.map(({ id }) => id).join(",")}
      </output>
    );
  };
  const client = createQueryClient();
  render(
    <QueryClientProvider client={client}>
      <Names />
    </QueryClientProvider>,
  );
  await new Promise((resolve) => setTimeout(resolve, 50));
  expect(screen.getByText("pending")).toBeTruthy();
  answer?.();
  await waitFor(() => expect(screen.getByText("dpb,tpb")).toBeTruthy());
  client.clear();
});
