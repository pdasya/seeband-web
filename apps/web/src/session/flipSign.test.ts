// @vitest-environment node
import { beforeEach, expect, test } from "vitest";

import { fitData, useSessionStore, type SessionData } from "@/session/store";

const state = () => useSessionStore.getState();

beforeEach(() => {
  useSessionStore.setState(useSessionStore.getInitialState(), true);
  useSessionStore.setState({
    data: {
      hall: {
        measurement: { temperature_k: [300, 400], values: [1e-7, 2e-7] },
        extrapolated: false,
        text: "300 1e-7\n400 2e-7",
      } as unknown as SessionData,
    },
  });
});

test("flipping the sign negates the values, says so, and flips back", () => {
  state().flipSign("hall");
  expect(state().data.hall?.measurement.values).toEqual([-1e-7, -2e-7]);
  expect(state().data.hall?.signFlipped).toBe(true);
  expect(state().data.hall?.text).toBe("300 1e-7\n400 2e-7");
  state().flipSign("hall");
  expect(state().data.hall?.measurement.values).toEqual([1e-7, 2e-7]);
  expect(state().data.hall?.signFlipped).toBe(false);
});

test("interpolated values of a flipped quantity are flipped too", () => {
  state().flipSign("hall");
  state().setInterpolationEnabled(true);
  state().finishInterpolation(
    {
      hall: {
        temperature_k: [300, 350],
        values: [1e-7, 1.5e-7],
        extrapolated: false,
      },
    } as never,
    [],
  );
  expect(fitData(state(), "hall")?.values).toEqual([-1e-7, -1.5e-7]);
});
