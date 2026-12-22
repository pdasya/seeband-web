import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { createFrameClock } from "./frame-clock";

beforeEach(() => {
  vi.useFakeTimers({
    toFake: ["requestAnimationFrame", "cancelAnimationFrame", "performance"],
  });
});
afterEach(() => {
  vi.useRealTimers();
});

test("every glide steps on the same frames, at most one each frame length", () => {
  const clock = createFrameClock(33);
  const a: number[] = [];
  const b: number[] = [];
  const stopA = clock.subscribe((now) => a.push(now));
  vi.advanceTimersByTime(20);
  const stopB = clock.subscribe((now) => b.push(now));
  vi.advanceTimersByTime(200);
  stopA();
  stopB();

  expect(a.length).toBeGreaterThan(3);
  expect(b).toEqual(a.slice(a.length - b.length));
  for (let i = 1; i < a.length; i += 1) {
    expect((a[i] ?? 0) - (a[i - 1] ?? 0)).toBeGreaterThanOrEqual(33);
  }
});

test("asks for no frames once nothing glides", () => {
  const clock = createFrameClock(33);
  const tick = vi.fn();
  const stop = clock.subscribe(tick);
  vi.advanceTimersByTime(100);
  stop();
  const ticks = tick.mock.calls.length;
  vi.advanceTimersByTime(100);

  expect(tick).toHaveBeenCalledTimes(ticks);
  expect(vi.getTimerCount()).toBe(0);
});

test("a glide that ends in its tick stops only itself", () => {
  const clock = createFrameClock(33);
  const other = vi.fn();
  const stopSelf = clock.subscribe(() => {
    stopSelf();
  });
  const stopOther = clock.subscribe(other);
  vi.advanceTimersByTime(100);
  stopOther();

  expect(other.mock.calls.length).toBeGreaterThan(1);
});

test("a glide that throws stops neither the others nor the next frames", () => {
  const reported = vi
    .spyOn(globalThis, "queueMicrotask")
    .mockImplementation(() => undefined);
  const clock = createFrameClock(33);
  const broken = vi.fn(() => {
    throw new Error("broken glide");
  });
  const working = vi.fn();
  const stopBroken = clock.subscribe(broken);
  const stopWorking = clock.subscribe(working);
  vi.advanceTimersByTime(100);
  stopBroken();
  stopWorking();

  expect(working.mock.calls.length).toBeGreaterThan(1);
  expect(working).toHaveBeenCalledTimes(broken.mock.calls.length);
  expect(reported).toHaveBeenCalledTimes(broken.mock.calls.length);
  reported.mockRestore();
});
