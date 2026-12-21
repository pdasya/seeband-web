import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { createFrameBatch } from "./frame-batch";

beforeEach(() => {
  vi.useFakeTimers({
    toFake: ["requestAnimationFrame", "cancelAnimationFrame", "setTimeout"],
  });
});
afterEach(() => {
  vi.useRealTimers();
});

test("what comes in one frame is applied together, in order, at the next frame", () => {
  const apply = vi.fn();
  const batch = createFrameBatch<number>(apply);
  batch.push(1);
  batch.push(2);

  expect(apply).not.toHaveBeenCalled();
  vi.advanceTimersToNextFrame();
  expect(apply.mock.calls).toEqual([[[1, 2]]]);
  batch.push(3);
  vi.advanceTimersToNextFrame();
  expect(apply.mock.calls).toEqual([[[1, 2]], [[3]]]);
});

test("a flush applies what waits at once, and nothing twice", () => {
  const apply = vi.fn();
  const batch = createFrameBatch<number>(apply);
  batch.push(1);
  batch.flush();

  expect(apply.mock.calls).toEqual([[[1]]]);
  vi.advanceTimersByTime(1000);
  expect(apply).toHaveBeenCalledTimes(1);
});
