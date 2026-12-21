import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { createDrawLoop, FRAME_MS } from "./frame-draw";

const clock = { nowMs: 0 };

const frame = () => {
  clock.nowMs += FRAME_MS;
  vi.advanceTimersToNextFrame();
};

beforeEach(() => {
  vi.useFakeTimers({
    toFake: ["requestAnimationFrame", "cancelAnimationFrame"],
  });
  clock.nowMs = 0;
  vi.spyOn(performance, "now").mockImplementation(() => clock.nowMs);
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

test("each chart draws once a frame, the latest of what it asked for", () => {
  const loop = createDrawLoop();
  const a = loop.chart();
  const b = loop.chart();
  const drawn: string[] = [];
  for (let i = 1; i <= 3; i += 1) {
    a.request(() => drawn.push(`a${String(i)}`));
    b.request(() => drawn.push(`b${String(i)}`));
  }

  expect(drawn).toEqual([]);
  frame();
  expect(drawn).toEqual(["a3", "b3"]);
  frame();
  expect(drawn).toEqual(["a3", "b3"]);
});

test("after drawings longer than a frame, as long again is left out", () => {
  const loop = createDrawLoop();
  const chart = loop.chart();
  const drawn: number[] = [];
  chart.request(() => {
    drawn.push(1);
    clock.nowMs += 3 * FRAME_MS;
  });
  frame();
  chart.request(() => drawn.push(2));
  frame();
  frame();
  expect(drawn).toEqual([1]);
  frame();
  frame();
  expect(drawn).toEqual([1, 2]);
  chart.request(() => drawn.push(3));
  frame();
  expect(drawn).toEqual([1, 2, 3]);
});

test("charts past a frame's time wait for a later frame, in their turn", () => {
  const loop = createDrawLoop();
  const [a, b, c] = [loop.chart(), loop.chart(), loop.chart()];
  const drawn: string[] = [];
  const slow = (name: string) => () => {
    drawn.push(name);
    clock.nowMs += FRAME_MS;
  };
  a.request(slow("a"));
  b.request(slow("b"));
  c.request(slow("c"));
  frame();
  expect(drawn).toEqual(["a", "b"]);
  a.request(slow("a2"));
  for (let i = 0; i < 4; i += 1) {
    frame();
  }
  expect(drawn).toEqual(["a", "b", "c", "a2"]);
});

test("a cancelled drawing never comes, and another chart's still does", () => {
  const loop = createDrawLoop();
  const a = loop.chart();
  const b = loop.chart();
  const drawA = vi.fn();
  const drawB = vi.fn();
  a.request(drawA);
  b.request(drawB);
  a.cancel();
  frame();

  expect(drawA).not.toHaveBeenCalled();
  expect(drawB).toHaveBeenCalledTimes(1);
});

test("a chart whose draw throws stops neither the others nor later frames", () => {
  const reported = vi
    .spyOn(globalThis, "queueMicrotask")
    .mockImplementation(() => undefined);
  const loop = createDrawLoop();
  const broken = loop.chart();
  const working = loop.chart();
  const drawn: string[] = [];
  broken.request(() => {
    throw new Error("broken chart");
  });
  working.request(() => drawn.push("w1"));
  frame();
  working.request(() => drawn.push("w2"));
  frame();

  expect(drawn).toEqual(["w1", "w2"]);
  expect(reported).toHaveBeenCalledTimes(1);
});
