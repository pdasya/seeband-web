import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import { useSessionStore } from "@entities/session";
import type * as SharedApi from "@shared/api";
import { ApiError, type FitEvent, type Schema } from "@shared/api";

import { runFit, stopFit } from "./fit-run";

/** A stream the test feeds by hand, and whose signal it can read. */
interface Stream {
  push: (event: FitEvent) => void;
  end: () => void;
  fail: (error: Error) => void;
  signal: AbortSignal;
}

const streams: Stream[] = [];

vi.mock("@shared/api", async (importOriginal) => ({
  ...(await importOriginal<typeof SharedApi>()),
  streamFit: (
    _client: unknown,
    _request: unknown,
    signal: AbortSignal,
  ): AsyncGenerator<FitEvent> => {
    const queue: (FitEvent | Error | null)[] = [];
    let wake: (() => void) | null = null;
    const put = (item: FitEvent | Error | null) => {
      queue.push(item);
      wake?.();
    };
    streams.push({
      push: put,
      end: () => {
        put(null);
      },
      fail: put,
      signal,
    });
    signal.addEventListener("abort", () => {
      // As fetch rejects on an abort; a plain Error, as jsdom's DOMException is not one.
      put(Object.assign(new Error("Aborted"), { name: "AbortError" }));
    });

    return (async function* events() {
      for (;;) {
        if (queue.length === 0) {
          await new Promise<void>((resolve) => {
            wake = resolve;
          });
        }
        const item = queue.shift();

        if (item === null || item === undefined) {
          return;
        }

        if (item instanceof Error) {
          throw item;
        }
        yield item;
      }
    })();
  },
}));

const RESULT = {
  parameters: { m_eff: 2 },
  status: "converged",
  parameter_errors: {},
  parameter_status: {},
  at_bounds: [],
  known_issues: [],
  held: [],
} as unknown as Schema<"FitResponse">;

const REQUEST = {
  model: "dpb",
  fit_mode: "dpb_s",
  start: { m_eff: 1 },
} as unknown as Schema<"FitApiRequest">;

const iteration = (value: number): FitEvent =>
  ({
    type: "iteration",
    iteration: value,
    parameters: { m_eff: value },
  }) as unknown as FitEvent;

const initial = useSessionStore.getState();
const fit = () => useSessionStore.getState().fit;

describe("a fit run outside any component", () => {
  beforeEach(() => {
    useSessionStore.setState({
      selection: { ...initial.selection, model: "dpb", fitMode: "dpb_s" },
      parameters: { dpb_s: { m_eff: 1 } },
    });
  });
  afterEach(() => {
    stopFit();
    streams.length = 0;
    useSessionStore.setState(initial, true);
  });

  test("applies its events in order and ends with the result", async () => {
    const running = runFit(REQUEST, []);
    const [stream] = streams;
    stream?.push({ type: "started" } as FitEvent);
    stream?.push(iteration(1.5));
    stream?.push({ type: "done", result: RESULT } as FitEvent);
    stream?.end();
    await running;

    expect(fit()).toMatchObject({ status: "done", result: RESULT });
    expect(useSessionStore.getState().parameters.dpb_s?.m_eff).toBe(2);
  });

  test("a Stop aborts the stream and keeps the values received before it", async () => {
    const running = runFit(REQUEST, []);
    const [stream] = streams;
    stream?.push({ type: "started" } as FitEvent);
    stream?.push(iteration(1.5));
    // Lets the stream deliver them, then waits for no frame: a Stop applies what came first.
    await new Promise((resolve) => {
      setTimeout(resolve, 0);
    });
    stopFit();
    await running;

    expect(stream?.signal.aborted).toBe(true);
    expect(fit().status).toBe("stopped");
    expect(useSessionStore.getState().parameters.dpb_s?.m_eff).toBe(1.5);
  });

  // streamFit turns a stream with no last event into this error (fit-stream.test.ts).
  test("a stream that ends with no last event is a failure, not a Stop", async () => {
    const running = runFit(REQUEST, []);
    const [stream] = streams;
    stream?.push({ type: "started" } as FitEvent);
    stream?.fail(new ApiError(0, "stream_ended", "ended"));
    await running;

    expect(fit()).toMatchObject({
      status: "failed",
      failure: { code: "stream_ended" },
    });
  });

  test("a newer fit ends the older one, whose late events and failure change nothing", async () => {
    const first = runFit(REQUEST, []);
    const [old] = streams;
    old?.push({ type: "started" } as FitEvent);
    const second = runFit(REQUEST, []);
    const newer = streams[1];

    expect(old?.signal.aborted).toBe(true);
    // A late event of the older run reaches nothing.
    old?.push({
      type: "done",
      result: { ...RESULT, parameters: { m_eff: 9 } },
    } as FitEvent);
    await first;
    newer?.push({ type: "started" } as FitEvent);
    newer?.push(iteration(3));
    newer?.push({ type: "done", result: RESULT } as FitEvent);
    newer?.end();
    await second;

    expect(fit()).toMatchObject({ status: "done", result: RESULT });
    expect(useSessionStore.getState().parameters.dpb_s?.m_eff).toBe(2);
  });
});
