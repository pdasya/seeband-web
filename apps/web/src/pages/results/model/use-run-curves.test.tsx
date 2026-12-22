import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type * as FitModel from "@entities/fit-model";
import type * as Session from "@entities/session";
import type { FitRun } from "@entities/session";
import type * as SharedApi from "@shared/api";
import type { Schema } from "@shared/api";

import { useRunCurves } from "./use-run-curves";

const answers: ((value: unknown) => void)[] = [];
const post = vi.fn(
  () =>
    new Promise((resolve) => {
      answers.push(resolve);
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

const wrapper = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={new QueryClient()}>
    {children}
  </QueryClientProvider>
);

describe("useRunCurves", () => {
  afterEach(() => {
    cleanup();
    post.mockClear();
    answers.length = 0;
  });

  it("asks for the second run's curve once the first has its answer", async () => {
    const models = [] as Schema<"ModelResponse">[];
    const { result } = renderHook(() => useRunCurves(run(1), run(2), models), {
      wrapper,
    });

    await waitFor(() => {
      expect(post).toHaveBeenCalledTimes(1);
    });
    expect(result.current.samePoints).toBe(true);

    answers[0]?.({ curves: {} });
    await waitFor(() => {
      expect(post).toHaveBeenCalledTimes(2);
    });
  });
});
