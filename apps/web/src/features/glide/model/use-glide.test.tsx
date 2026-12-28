import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  type LiveCalc,
  type LiveCurves,
  type SessionState,
  useSessionStore,
} from "@entities/session";
import type { Schema } from "@shared/api";

import { FIT_TAIL_MS, SETTLE_MS } from "../api/glide";
import {
  MAX_GLIDE_POINTS,
  useChartMotion,
  useFitMotion,
  useGlidingCurves,
  useGlidingValues,
} from "./use-glide";

describe("useGlidingValues", () => {
  beforeEach(() => {
    vi.useFakeTimers({
      toFake: ["requestAnimationFrame", "cancelAnimationFrame", "performance"],
    });
  });
  afterEach(() => {
    // Before the real timers, so that a glide still running ends on the fake clock it began on.
    cleanup();
    vi.useRealTimers();
  });

  it("shows a change at once when nothing moves", () => {
    const { result, rerender } = renderHook(
      ({ values }) => useGlidingValues(values, false),
      { initialProps: { values: { a: 1 } } },
    );
    rerender({ values: { a: 100 } });
    expect(result.current.a).toBe(100);
  });

  it("glides towards a change while a fit runs and ends exactly on it", () => {
    const { result, rerender } = renderHook(
      ({ values }) => useGlidingValues(values, true),
      { initialProps: { values: { a: 1 } } },
    );
    const target = { a: 100 };
    rerender({ values: target });
    expect(result.current.a).toBe(1);
    act(() => {
      vi.advanceTimersByTime(300);
    });
    expect(result.current.a).toBeGreaterThan(1);
    expect(result.current.a).toBeLessThan(100);
    act(() => {
      vi.advanceTimersByTime(SETTLE_MS);
    });
    expect(result.current).toBe(target);
  });

  it("turns towards a newer target from where it is", () => {
    const { result, rerender } = renderHook(
      ({ values }) => useGlidingValues(values, true),
      { initialProps: { values: { a: 0 } } },
    );
    rerender({ values: { a: 10 } });
    act(() => {
      vi.advanceTimersByTime(200);
    });
    const midway = result.current.a ?? Number.NaN;
    rerender({ values: { a: -10 } });
    act(() => {
      vi.advanceTimersByTime(50);
    });
    expect(result.current.a).toBeLessThan(midway);
    expect(result.current.a).toBeGreaterThan(-10);
  });

  it("still moves when targets come faster than frames", () => {
    const { result, rerender } = renderHook(
      ({ values }) => useGlidingValues(values, true),
      { initialProps: { values: { a: 0 } } },
    );
    for (let i = 1; i <= 20; i += 1) {
      rerender({ values: { a: 100 + i } });
      act(() => {
        vi.advanceTimersByTime(10);
      });
    }
    expect(result.current.a).toBeGreaterThan(20);
  });
});

describe("useGlidingCurves", () => {
  const FIT = useSessionStore.getState().fit;

  beforeEach(() => {
    vi.useFakeTimers({
      toFake: ["requestAnimationFrame", "cancelAnimationFrame", "performance"],
    });
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    useSessionStore.setState({ fit: FIT });
  });

  const calc = (value: number, state: Partial<LiveCalc> = {}): LiveCalc => ({
    result: {
      temperature_k: [100],
      curves: { s: [value] },
    } as unknown as Schema<"CalcResponse">,
    busy: false,
    error: null,
    ...state,
  });
  const EMPTY: LiveCalc = { result: null, busy: false, error: null };
  const withDerived = (measured: LiveCalc) =>
    ({
      measured,
      derived: new Proxy({}, { get: () => EMPTY }),
    }) as unknown as LiveCurves;
  const glide = (first: LiveCalc) => {
    const { result, rerender } = renderHook(
      ({ curves }) => useGlidingCurves(curves, true).measured,
      { initialProps: { curves: withDerived(first) } },
    );

    return {
      value: () => result.current.result?.curves.s?.[0],
      behind: () => result.current.behind === true,
      show: (next: LiveCalc) => {
        rerender({ curves: withDerived(next) });
      },
    };
  };

  it("is behind until the glide ends on the answer", () => {
    const chart = glide(calc(1));
    chart.show(calc(100));
    expect(chart.value()).toBe(1);
    expect(chart.behind()).toBe(true);
    act(() => {
      vi.advanceTimersByTime(SETTLE_MS + 100);
    });
    expect(chart.value()).toBe(100);
    expect(chart.behind()).toBe(false);
  });

  it("puts a curve that was outdated in place at once", () => {
    const old = calc(1);
    const chart = glide(old);
    chart.show({ ...old, outdated: true });
    chart.show(calc(100));
    expect(chart.value()).toBe(100);
    expect(chart.behind()).toBe(false);
    // The next answer glides again.
    chart.show(calc(50));
    expect(chart.value()).toBe(100);
  });

  it("glides through a fit's iterations, however late", () => {
    useSessionStore.setState({
      fit: {
        status: "running",
        iteration: 1,
        lastStart: null,
        lastParameters: null,
      } as unknown as SessionState["fit"],
    });
    const old = calc(1);
    const chart = glide(old);
    chart.show({ ...old, outdated: true });
    chart.show(calc(100));
    expect(chart.value()).toBe(1);
  });
});

describe("useFitMotion", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    useSessionStore.setState({ fit: { status: "idle" } });
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    useSessionStore.setState({ fit: { status: "idle" } });
  });

  const running = {
    status: "running",
    iteration: null,
    lastParameters: null,
  } as const;

  it("moves while a fit runs, and after it only with a tail, for a while", () => {
    const withTail = renderHook(() => useFitMotion({ tail: true }));
    const without = renderHook(() => useFitMotion({ tail: false }));
    expect(withTail.result.current).toBe(false);
    act(() => {
      useSessionStore.setState({ fit: running });
    });
    expect(withTail.result.current).toBe(true);
    expect(without.result.current).toBe(true);
    act(() => {
      useSessionStore.setState({
        fit: { status: "stopped", iteration: 3, lastParameters: null },
      });
    });
    expect(withTail.result.current).toBe(true);
    expect(without.result.current).toBe(false);
    act(() => {
      vi.advanceTimersByTime(FIT_TAIL_MS);
    });
    expect(withTail.result.current).toBe(false);
  });

  it("never moves with reduced motion", () => {
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query.includes("reduce"),
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
    useSessionStore.setState({ fit: running });
    const { result } = renderHook(() => useFitMotion({ tail: true }));
    expect(result.current).toBe(false);
  });
});

describe("useChartMotion", () => {
  const initial = useSessionStore.getState();
  afterEach(() => {
    cleanup();
    useSessionStore.setState(initial, true);
  });

  const withPoints = (points: number) => {
    const temperatureK = Array.from({ length: points }, (_, i) => 100 + i);
    const measurement = {
      temperature_k: temperatureK,
      values: temperatureK.map(() => 1e-4),
      points,
      min_temperature_k: 100,
      max_temperature_k: 100 + points - 1,
      loaded_as: "seebeck",
    };
    useSessionStore.setState({
      data: {
        seebeck: {
          measurement,
          source: { kind: "file", name: "s.txt" },
          extrapolated: false,
          text: "",
        },
      },
    } as Partial<SessionState>);
  };

  it("glides with few points, and draws each answer once with many", () => {
    withPoints(MAX_GLIDE_POINTS);
    const { result, rerender } = renderHook(() => useChartMotion());
    expect(result.current).toBe(true);

    act(() => {
      withPoints(MAX_GLIDE_POINTS + 1);
    });
    rerender();
    expect(result.current).toBe(false);
  });

  it("counts interpolated values too", () => {
    withPoints(10);
    const { result, rerender } = renderHook(() => useChartMotion());
    expect(result.current).toBe(true);

    const temperatureK = Array.from(
      { length: MAX_GLIDE_POINTS + 1 },
      (_, i) => 100 + i,
    );
    act(() => {
      useSessionStore.setState((state) => ({
        interpolation: {
          ...state.interpolation,
          values: {
            seebeck: {
              temperature_k: temperatureK,
              values: temperatureK.map(() => 1e-4),
              extrapolated: false,
              range_limited: false,
              measured_points_in_range: 10,
              underdetermined: false,
            },
          },
        },
      }));
    });
    rerender();
    expect(result.current).toBe(false);
  });
});
