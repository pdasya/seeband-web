// @vitest-environment jsdom
import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { apiClient, createQueryClient } from "@shared/api";

import { useSessionStore } from "../model/store";
import { useModels } from "./use-models";

const original = useSessionStore.getState();
afterEach(() => {
  cleanup();
  useSessionStore.setState(original, true);
  vi.restoreAllMocks();
});

interface GetOptions {
  params?: { query?: { parameterization?: string } };
}

/** Answers each `apiClient.GET` by the URL it asks for. */
const answerGets = (answer: (url: string) => Promise<unknown>) =>
  vi.spyOn(apiClient, "GET").mockImplementation((async (
    path: string,
    options?: GetOptions,
  ) => {
    const parameterization = options?.params?.query?.parameterization;
    const url =
      parameterization === undefined
        ? path
        : `${path}?parameterization=${parameterization}`;

    return { data: await answer(url), response: new Response() };
  }) as never);

const Catalog = () => {
  const { data } = useModels();

  return <output>{data?.models[0]?.name}</output>;
};

test("new sessions request the metadata of μ at 300 K and restored density sessions request historical metadata", async () => {
  const requests: string[] = [];
  answerGets(async (url) => {
    requests.push(url);
    const density = url.includes("explicit_density_v1");

    return {
      models: [
        {
          id: "dpb",
          name: density ? "Historical density" : "Potential at 300 K",
        },
      ],
    };
  });
  const client = createQueryClient();
  render(
    <QueryClientProvider client={client}>
      <Catalog />
    </QueryClientProvider>,
  );
  await waitFor(() =>
    expect(screen.getByText("Potential at 300 K")).toBeTruthy(),
  );
  // Three bands are listed only with their own parameterization, so their list comes too.
  expect(requests.sort()).toEqual([
    "/api/models?parameterization=band_composition_v1",
    "/api/models?parameterization=explicit_potential_v1",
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
  answerGets(async (url) => {
    const three = url.includes("band_composition_v1");

    if (three) {
      await composition;
    }

    return {
      models: [{ id: three ? "tpb" : "dpb", name: three ? "Three" : "Two" }],
    };
  });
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
