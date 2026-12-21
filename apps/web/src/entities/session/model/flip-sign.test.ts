// @vitest-environment node
import { beforeEach, expect, test } from "vitest";

import type { SessionData } from "@entities/measurement/@x/session";

import { fitData, useSessionStore } from "./store";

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

test("a Hall sign conflict outlasts an estimate on its way and a flip", () => {
  const seebeck = { temperature_k: [300, 400], values: [-1e-4, -2e-4] };
  useSessionStore.setState({
    data: {
      ...state().data,
      seebeck: { measurement: seebeck } as unknown as SessionData,
    },
  });
  state().guessFinished(
    { kind: "unchanged", warnings: ["hall_positive_on_n"] },
    "spb",
    seebeck as never,
  );
  state().guessStarted();
  state().flipSign("hall");
  state().guessDropped();
  expect(state().hallSignConflict?.code).toBe("hall_positive_on_n");
  expect(state().hallSignConflict?.hallTemperatures).toBe(
    state().data.hall?.measurement.temperature_k,
  );
});
