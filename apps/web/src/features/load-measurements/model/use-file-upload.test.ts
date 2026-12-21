import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { SessionData } from "@entities/measurement";
import { useSessionStore } from "@entities/session";
import { apiClient, type Schema } from "@shared/api";

import { useFileUpload } from "./use-file-upload";

/** An answer of the client, as openapi-fetch gives it. */
const answered = (data: unknown) =>
  Promise.resolve({ data, response: new Response() }) as never;

const state = () => useSessionStore.getState();

beforeEach(() => {
  useSessionStore.setState(useSessionStore.getInitialState(), true);
  useSessionStore.setState({
    data: {
      hall: {
        measurement: { temperature_k: [300, 400], values: [1e-7, 2e-7] },
        extrapolated: false,
        text: "300 1e-7\n400 2e-7",
        readAs: [
          { column: 0, role: "temperature", unit: "K", unit_source: "default" },
          { column: 1, role: "hall", unit: "m^3/C", unit_source: "default" },
        ],
      } as unknown as SessionData,
    },
  });
});

afterEach(() => {
  vi.restoreAllMocks();
});

test("reading a flipped file in another unit gives its values as written, not flipped", async () => {
  state().flipSign("hall");
  vi.spyOn(apiClient, "POST").mockReturnValue(
    answered({
      mapping: [
        { column: 0, role: "temperature", unit: "K", unit_source: "default" },
        { column: 1, role: "hall", unit: "cm^3/C", unit_source: "chosen" },
      ],
      measurements: {
        hall: { temperature_k: [300, 400], values: [1e-13, 2e-13], points: 2 },
      },
      errors: [],
      warnings: [],
      preview: [],
      preview_text: [],
      preview_si: [],
    } as unknown as Schema<"ParseResponse">),
  );
  const { result } = renderHook(() => useFileUpload("hall"));

  await act(() => result.current.changeUnit("hall", "cm^3/C"));

  expect(state().data.hall?.measurement.values).toEqual([1e-13, 2e-13]);
  expect(state().data.hall?.signFlipped).toBeUndefined();
});
