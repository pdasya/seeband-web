import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { useLate } from "./use-live-curves";

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const wait = (ms: number) => {
  act(() => {
    vi.advanceTimersByTime(ms);
  });
};

test("an answer is late 0.6 s after the change, and not once it is there", () => {
  const { result, rerender } = renderHook(
    ({ pending, answers }) => useLate(pending, answers),
    { initialProps: { pending: false, answers: "a" } },
  );
  rerender({ pending: true, answers: "a" });
  wait(599);
  expect(result.current).toBe(false);
  wait(1);
  expect(result.current).toBe(true);

  rerender({ pending: false, answers: "b" });
  expect(result.current).toBe(false);
  // The next change waits its own 0.6 s.
  rerender({ pending: true, answers: "b" });
  expect(result.current).toBe(false);
});

test("curves that follow a drag, always one answer behind, are not late", () => {
  const { result, rerender } = renderHook(
    ({ answers }) => useLate(true, answers),
    { initialProps: { answers: 0 } },
  );
  for (let answers = 1; answers < 6; answers += 1) {
    wait(400);
    rerender({ answers });
    expect(result.current).toBe(false);
  }
});
