import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type * as FitModel from "@entities/fit-model";
import type * as Session from "@entities/session";
import type { FitRun } from "@entities/session";
import type * as SharedApi from "@shared/api";
import type { Schema } from "@shared/api";

import { useRunCurves } from "./use-run-curves";

const answers: {
  resolve: (value: unknown) => void;
  reject: (error: Error) => void;
}[] = [];
const post = vi.fn(
  () =>
    new Promise((resolve, reject) => {
      answers.push({ resolve, reject });
    }),
);

vi.mock("@shared/api", async (importOriginal) => ({
  ...(await importOriginal<typeof SharedApi>()),
  apiClient: { POST: (...args: unknown[]) => post(...(args as [])) },
  unwrap: (promise: Promise<unknown>) => promise,
}));
vi.mock("@entities/fit-model", async (importOriginal) => ({
  ...(await importOriginal<typeof FitModel>()),
  fitModeOf: () => ({ id: "spb_s" }),
}));
vi.mock("@entities/session", async (importOriginal) => ({
  ...(await importOriginal<typeof Session>()),
  calcRequest: (state: { parameters: Record<string, unknown> }) => ({
    measurements: {},
    parameters: state.parameters,
  }),
}));

const run = (number: number): FitRun =>
  ({
    number,
    finishedAt: "2026-12-22T10:00:00.000Z",
    selection: { model: "spb", fitMode: "spb_s" },
    parameters: { fermi_energy: number },
    data: {},
    interpolation: {},
  }) as unknown as FitRun;

let client = new QueryClient();
const wrapper = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={client}>{children}</QueryClientProvider>
);

describe("useRunCurves", () => {
  const models = [] as Schema<"ModelResponse">[];
  const first = run(1);
  const second = run(2);

  beforeEach(() => {
    client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  });
  afterEach(() => {
    cleanup();
    post.mockClear();
    answers.length = 0;
  });

  it("asks for the second run's curve once the first has its answer", async () => {
    const { result } = renderHook(() => useRunCurves(first, second, models), {
      wrapper,
    });

    await waitFor(() => {
      expect(post).toHaveBeenCalledTimes(1);
    });
    await act(() => new Promise((resolve) => setTimeout(resolve, 50)));
    expect(post).toHaveBeenCalledTimes(1);
    expect(result.current.samePoints).toBe(true);

    await act(async () => {
      answers[0]?.resolve({ curves: {} });
    });
    await waitFor(() => {
      expect(post).toHaveBeenCalledTimes(2);
    });
  });

  it("asks for the second when the first fails", async () => {
    renderHook(() => useRunCurves(first, second, models), { wrapper });

    await waitFor(() => {
      expect(post).toHaveBeenCalledTimes(1);
    });
    await act(async () => {
      answers[0]?.reject(new Error("refused"));
    });
    await waitFor(() => {
      expect(post).toHaveBeenCalledTimes(2);
    });
  });

  it("asks once for the same run on both sides", async () => {
    renderHook(() => useRunCurves(first, first, models), { wrapper });

    await waitFor(() => {
      expect(post).toHaveBeenCalledTimes(1);
    });
    await act(async () => {
      answers[0]?.resolve({ curves: {} });
    });
    await act(() => new Promise((resolve) => setTimeout(resolve, 50)));
    expect(post).toHaveBeenCalledTimes(1);
  });
});
