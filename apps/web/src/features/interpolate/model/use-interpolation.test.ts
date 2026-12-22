import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import type * as Session from "@entities/session";
import { useSessionStore } from "@entities/session";
import type * as SharedApi from "@shared/api";
import { ApiError } from "@shared/api";

import { useInterpolation } from "./use-interpolation";

interface Sent {
  body: { text: string; interpolate: object };
  signal: AbortSignal;
  answer: (value: unknown) => void;
  fail: (error: Error) => void;
}

const sent: Sent[] = [];

vi.mock("@shared/api", async (importOriginal) => ({
  ...(await importOriginal<typeof SharedApi>()),
  // openapi-fetch's answer, which the real unwrap reads.
  apiClient: {
    POST: (_path: string, { body, signal }: Omit<Sent, "answer" | "fail">) =>
      new Promise((resolve, reject) => {
        sent.push({
          body,
          signal,
          answer: (data) => {
            resolve({ data, response: new Response(null, { status: 200 }) });
          },
          fail: reject,
        });
      }),
  },
}));
vi.mock("@entities/session", async (importOriginal) => ({
  ...(await importOriginal<typeof Session>()),
  useModels: () => ({
    data: {
      models: [
        { default_min_temperature_k: 50, default_max_temperature_k: 800 },
      ],
    },
  }),
}));

const entry = (text: string) => ({
  measurement: {
    temperature_k: [100, 200],
    values: [1, 2],
    points: 2,
    min_temperature_k: 100,
    max_temperature_k: 200,
    loaded_as: "seebeck",
  },
  source: { kind: "file", name: `${text}.txt` },
  extrapolated: false,
  text,
});

const answerFor = (quantity: string, failed = false) => ({
  interpolated: failed ? {} : { [quantity]: { temperature_k: [100] } },
  interpolation_failed: failed ? [quantity] : [],
  interpolation_failure_reasons: failed ? { [quantity]: "too_short" } : {},
});

const initial = useSessionStore.getState();
const interpolation = () => useSessionStore.getState().interpolation;

describe("interpolation in the shell", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    useSessionStore.setState({
      data: {
        seebeck: entry("s"),
        resistivity: entry("r"),
      } as unknown as Session.SessionState["data"],
      interpolation: { ...initial.interpolation, enabled: true },
    });
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    sent.length = 0;
    useSessionStore.setState(initial, true);
  });

  test("asks once per loaded file after a pause, and keeps each answer apart", async () => {
    renderHook(() => {
      useInterpolation();
    });
    expect(interpolation().loading).toBe(true);
    expect(sent).toHaveLength(0);

    act(() => {
      vi.advanceTimersByTime(300);
    });
    expect(sent.map(({ body }) => body.text)).toEqual(["s", "r"]);
    expect(sent[0]?.body.interpolate).toEqual({
      min_temperature_k: 50,
      max_temperature_k: 800,
    });

    await act(async () => {
      sent[0]?.answer(answerFor("seebeck"));
      sent[1]?.answer(answerFor("resistivity", true));
      await vi.runAllTimersAsync();
    });

    expect(interpolation()).toMatchObject({
      loading: false,
      values: { seebeck: { temperature_k: [100] } },
      failed: ["resistivity"],
      failureReasons: { resistivity: "too_short" },
    });
  });

  test("a change within the pause sends only the latest range", () => {
    renderHook(() => {
      useInterpolation();
    });
    act(() => {
      vi.advanceTimersByTime(100);
    });
    act(() => {
      useSessionStore.setState((state) => ({
        selection: { ...state.selection, minTemperatureK: 100 },
      }));
    });
    act(() => {
      vi.advanceTimersByTime(300);
    });

    expect(sent).toHaveLength(2);
    expect(sent[0]?.body.interpolate).toEqual({
      min_temperature_k: 100,
      max_temperature_k: 800,
    });
  });

  test("turning it off stops a request on its way, whose answer then changes nothing", async () => {
    renderHook(() => {
      useInterpolation();
    });
    act(() => {
      vi.advanceTimersByTime(300);
    });
    act(() => {
      useSessionStore.setState((state) => ({
        interpolation: { ...state.interpolation, enabled: false },
      }));
    });

    expect(sent.every(({ signal }) => signal.aborted)).toBe(true);
    expect(interpolation().loading).toBe(false);
    await act(async () => {
      sent[0]?.fail(new ApiError(0, "network_error", "aborted"));
      sent[1]?.answer(answerFor("resistivity"));
      await vi.runAllTimersAsync();
    });
    expect(interpolation().values).toEqual({});
  });
});
