import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SETTLE_MS } from "@/model/glide";
import { useGlidingValues } from "@/model/useGlide";

describe("useGlidingValues", () => {
  beforeEach(() => {
    vi.useFakeTimers({
      toFake: ["requestAnimationFrame", "cancelAnimationFrame", "performance"],
    });
  });
  afterEach(() => {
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
