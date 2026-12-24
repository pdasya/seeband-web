// @vitest-environment node
import { beforeEach, describe, expect, test } from "vitest";

import {
  hasOpenUnitDoubt,
  type SessionData,
} from "@entities/measurement/@x/session";
import type { Schema } from "@shared/api";

import { createSessionStore, currentGuess, fitData, holdsFiles } from "./store";

const RESULT: Schema<"FitResponse"> = {
  parameters: { m_eff: 1 },
  status: "converged",
  parameter_errors: {},
  parameter_status: {},
  at_bounds: [],
  known_issues: [],
  held: [],
};
const DATA: SessionData = {
  measurement: {
    temperature_k: [100],
    values: [1e-4],
    points: 1,
    min_temperature_k: 100,
    max_temperature_k: 100,
    loaded_as: "seebeck",
  },
  source: { kind: "demo", messageKey: "demo_dataset.synthetic" },
  extrapolated: false,
  text: "T S\n100 1e-4\n",
};

let store: ReturnType<typeof createSessionStore>;
const state = () => store.getState();

beforeEach(() => {
  store = createSessionStore();
});

test("removing measurements preserves model preview settings", () => {
  const store = createSessionStore();
  store.getState().setParameter("dpb_s_rho", "band_gap", 1500, []);
  store.getState().setData("seebeck", DATA);
  const before = store.getState();
  store.getState().removeData("seebeck");
  expect(store.getState().data).toEqual({});
  expect(store.getState().parameters).toEqual(before.parameters);
  expect(store.getState().selection).toEqual(before.selection);
  expect(store.getState().parameterResets).toBe(before.parameterResets);
});

describe("a fit", () => {
  test("goes from waiting through its events to a result", () => {
    const run = state().fitRequested();
    expect(state().fit).toEqual({ status: "waiting" });

    state().fitEvent(run, { type: "started" });
    expect(state().fit).toEqual({
      status: "running",
      iteration: null,
      lastParameters: null,
    });

    state().fitEvent(run, {
      type: "iteration",
      iteration: 2,
      parameters: { m_eff: 0.5, A: null },
    });
    expect(state().fit).toEqual({
      status: "running",
      iteration: 2,
      lastParameters: { m_eff: 0.5, A: null },
    });

    state().fitEvent(run, { type: "done", result: RESULT });
    expect(state().fit).toEqual({ status: "done", result: RESULT });
  });

  test("an engine fit keeps each iteration's χ² through to its result and a stop", () => {
    const run = state().fitRequested();
    state().fitEvent(run, { type: "started" });
    const step = (iteration: number, chi2: number, stage: "quick" | "all") =>
      state().fitEvent(run, {
        type: "iteration",
        iteration,
        parameters: { m_eff: iteration },
        chi2,
        stage,
        elapsed_s: iteration / 10,
      });
    step(1, 90, "quick");
    step(4, 50, "all");
    const trace = [
      {
        iteration: 1,
        chi2: 90,
        stage: "quick",
        start: null,
        elapsedS: 0.1,
        parameters: { m_eff: 1 },
      },
      {
        iteration: 4,
        chi2: 50,
        stage: "all",
        start: null,
        elapsedS: 0.4,
        parameters: { m_eff: 4 },
      },
    ];
    expect(state().fit).toEqual({
      status: "running",
      iteration: 4,
      lastParameters: { m_eff: 4 },
      trace,
    });
    state().fitEvent(run, { type: "done", result: RESULT });
    expect(state().fit).toEqual({ status: "done", result: RESULT, trace });

    const again = state().fitRequested();
    state().fitEvent(again, { type: "started" });
    expect(state().fit).toEqual({
      status: "running",
      iteration: null,
      lastParameters: null,
    });
    state().fitEvent(again, {
      type: "iteration",
      iteration: 2,
      parameters: { m_eff: 2 },
      chi2: 7,
      stage: "quick",
      elapsed_s: 0.2,
    });
    state().fitStopped(again);
    const stopped = state().fit;
    expect(stopped.status === "stopped" && stopped.trace?.length).toBe(1);
  });

  test("after a stop, the last values received stay", () => {
    const run = state().fitRequested();
    state().fitEvent(run, { type: "started" });
    state().fitEvent(run, {
      type: "iteration",
      iteration: 1,
      parameters: { m_eff: 0.5 },
    });

    state().fitStopped(run);

    expect(state().fit).toEqual({
      status: "stopped",
      iteration: 1,
      lastParameters: { m_eff: 0.5 },
    });
  });

  test("after a stop, the best iteration of the last one's stage and run stays", () => {
    const run = state().fitRequested({ fitMode: "dpb_s_rho", modes: [] });
    state().fitEvent(run, { type: "started" });
    const send = (
      iteration: number,
      chi2: number,
      stage: "quick" | "all",
      start: string,
      a: number,
    ) => {
      state().fitEvent(run, {
        type: "iteration",
        iteration,
        parameters: { A: a },
        chi2,
        stage,
        start,
        elapsed_s: iteration / 10,
      });
    };
    send(1, 2, "quick", "start", 1);
    send(2, 9, "all", "start", 2);
    send(3, 3, "all", "start", 3);
    send(4, 1, "all", "without band 2:all:start", 4);
    send(5, 8, "all", "lhs[0]", 5);
    send(6, 6, "all", "lhs[0]", 6);

    state().fitStopped(run);

    const fit = state().fit;
    // Not the worse start refined last, nor a subset run or another stage with lower χ².
    expect(fit.status === "stopped" && fit.kept).toBe(2);
    expect(fit.status === "stopped" && fit.lastParameters).toEqual({ A: 3 });
    expect(fit.status === "stopped" && fit.iteration).toBe(6);
    expect(state().parameters.dpb_s_rho).toEqual({ A: 3 });
  });

  test("a stop while waiting has no values", () => {
    const run = state().fitRequested();

    state().fitStopped(run);

    expect(state().fit).toEqual({
      status: "stopped",
      iteration: null,
      lastParameters: null,
    });
  });

  test("events after a stop do not change it", () => {
    const run = state().fitRequested();
    state().fitStopped(run);
    const stopped = state().fit;

    state().fitEvent(run, { type: "done", result: RESULT });
    state().fitFailed(run, { code: "stream_ended", message: "m", details: [] });

    expect(state().fit).toBe(stopped);
  });

  test("an error event fails it, with the code to translate", () => {
    const error = { code: "fit_timeout", message: "m", details: [] };
    const run = state().fitRequested();

    state().fitEvent(run, { type: "error", error });

    expect(state().fit).toEqual({ status: "failed", failure: error });
  });

  test("a second run ignores everything from the first", () => {
    const first = state().fitRequested();
    state().fitEvent(first, { type: "started" });
    const second = state().fitRequested();
    expect(state().fit).toEqual({ status: "waiting" });

    state().fitEvent(first, { type: "done", result: RESULT });
    state().fitEvent(first, {
      type: "iteration",
      iteration: 9,
      parameters: {},
    });
    state().fitStopped(first);
    state().fitFailed(first, {
      code: "stream_ended",
      message: "m",
      details: [],
    });
    expect(state().fit).toEqual({ status: "waiting" });

    state().fitEvent(second, { type: "done", result: RESULT });
    expect(state().fit).toEqual({ status: "done", result: RESULT });
  });

  test("a stop with no fit running does nothing", () => {
    state().fitStopped(0);

    expect(state().fit).toEqual({ status: "idle" });
  });
});

test("an unset absolute-mass flag replaces a stored one", () => {
  const store = createSessionStore();
  store.getState().setSelection({ fitAbsoluteMass: false });
  store.getState().setSelection({ fitAbsoluteMass: undefined });
  expect(store.getState().selection.fitAbsoluteMass).toBeUndefined();
});

describe("held parameters", () => {
  test("are kept for each mode, once each, and a reset releases those of its mode", () => {
    state().setHeld("dpb_s", "band_gap", true, []);
    state().setHeld("dpb_s", "band_gap", true, []);
    state().setHeld("dpb_s", "m_eff", true, []);
    state().setHeld("spb_s_rho", "A", true, []);
    state().setHeld("dpb_s", "m_eff", false, []);
    expect(state().held).toEqual({ dpb_s: ["band_gap"], spb_s_rho: ["A"] });

    state().resetParameters("dpb_s", []);
    expect(state().held).toEqual({ spb_s_rho: ["A"] });
  });
});

describe("a change after a result", () => {
  test.each([
    ["data", () => state().setData("seebeck", DATA)],
    ["removed data", () => state().removeData("seebeck")],
    ["selection", () => state().setSelection({ fitMode: "dpb_s" })],
    ["parameters", () => state().setParameters("dpb_s", { m_eff: 2 }, [], [])],
    ["one parameter", () => state().setParameter("dpb_s", "m_eff", 2, [])],
    ["a held parameter", () => state().setHeld("dpb_s", "band_gap", true, [])],
  ])("%s clears the result, which no longer matches", (_, change) => {
    state().fitEvent(state().fitRequested(), { type: "done", result: RESULT });

    change();

    expect(state().fit).toEqual({ status: "idle" });
  });

  test("it leaves a running fit alone, as stopping it is the caller's", () => {
    state().fitEvent(state().fitRequested(), { type: "started" });

    state().setParameter("dpb_s", "m_eff", 2, []);

    expect(state().fit.status).toBe("running");
    expect(state().parameters).toEqual({ dpb_s: { m_eff: 2 } });
  });
});

describe("the source of data", () => {
  const FILE = { name: "a.csv", text: "T S", mapping: [], table: null };
  const TABLE = {
    column_count: 2,
    row_count: 1,
    preview: [],
    mapping: [{ column: 0, role: "temperature" }],
    measurements: {},
    errors: [],
    warnings: [],
    warnings_omitted: 0,
  } as unknown as Schema<"ParseResponse">;

  test("changing it clears the data and the table, and leaves a running fit", () => {
    state().setData("seebeck", DATA);
    state().startSingleFile(FILE);
    state().fitEvent(state().fitRequested(), { type: "started" });

    state().setDataMode("single");

    expect(state().dataMode).toBe("single");
    expect(state().data).toEqual({});
    expect(state().singleFile).toBeNull();
    expect(state().fit.status).toBe("running");
  });

  test("coming back brings the files of that way", () => {
    state().setData("seebeck", DATA);
    state().setDataMode("single");
    const request = state().startSingleFile(FILE);
    state().finishSingleFile(TABLE);
    state().setData("hall", DATA);

    state().setDataMode("separate");
    expect(state().data).toEqual({ seebeck: DATA });
    expect(state().singleFile).toBeNull();

    state().setDataMode("single");
    expect(state().data).toEqual({ hall: DATA });
    expect(state().singleFile).toMatchObject({ table: TABLE, loading: false });
    expect(state().singleFile?.request).not.toBe(request);
  });

  test("a table still being read does not stay", () => {
    state().setDataMode("single");
    state().startSingleFile(FILE);

    state().setDataMode("separate");
    state().setDataMode("single");

    expect(state().singleFile).toBeNull();
  });

  test("a change of mapping on its way leaves the last answer", () => {
    state().setDataMode("single");
    state().startSingleFile(FILE);
    state().finishSingleFile(TABLE);
    state().startSingleFile({ ...FILE, mapping: [], table: TABLE });

    state().setDataMode("separate");
    state().setDataMode("single");

    expect(state().singleFile).toMatchObject({
      table: TABLE,
      mapping: TABLE.mapping,
      loading: false,
    });
  });

  test("files in either way count as files to lose", () => {
    expect(holdsFiles(state())).toBe(false);

    state().setData("seebeck", DATA);
    expect(holdsFiles(state())).toBe(true);

    state().setDataMode("single");
    expect(holdsFiles(state())).toBe(true);

    state().setDataMode("separate");
    state().removeData("seebeck");
    expect(holdsFiles(state())).toBe(false);
  });

  test("a read not yet answered is no file to lose", () => {
    state().setDataMode("single");
    state().startSingleFile(FILE);

    expect(holdsFiles(state())).toBe(false);
  });

  test("choosing the same one again clears nothing", () => {
    state().setData("seebeck", DATA);

    state().setDataMode("separate");

    expect(state().data).toEqual({ seebeck: DATA });
  });

  test("each read of a table has a new id, and failing keeps the last table", () => {
    const first = state().startSingleFile(FILE);
    const second = state().startSingleFile(FILE);
    state().failSingleFile("message");

    expect(second).toBeGreaterThan(first);
    expect(state().singleFile).toMatchObject({
      loading: false,
      failure: "message",
    });
  });
});

describe("interpolation", () => {
  const VALUES = {
    temperature_k: [50, 100],
    values: [5, 6],
    extrapolated: true,
    range_limited: false,
    measured_points_in_range: 1,
    underdetermined: false,
  };
  const measured = () => fitData(state(), "seebeck");

  test("off, a fit reads the measured data", () => {
    state().setData("seebeck", DATA);

    expect(measured()).toEqual({
      temperature_k: [100],
      values: [1e-4],
      extrapolated: false,
    });
  });

  test("on, a fit reads the interpolated values, and says that they are made up", () => {
    state().setData("seebeck", DATA);
    state().setInterpolationEnabled(true);
    state().finishInterpolation({ seebeck: VALUES }, []);

    expect(measured()).toEqual({
      temperature_k: [50, 100],
      values: [5, 6],
      extrapolated: true,
    });
  });

  test("turning it off restores the measured data exactly", () => {
    state().setData("seebeck", DATA);
    const before = state().data.seebeck;
    state().setInterpolationEnabled(true);
    state().finishInterpolation({ seebeck: VALUES }, []);

    state().setInterpolationEnabled(false);

    expect(state().data.seebeck).toBe(before);
    expect(state().interpolation.values).toEqual({});
    expect(measured()?.values).toEqual([1e-4]);
  });

  test.each([
    ["not answered yet", undefined],
    ["a value that is not finite", { ...VALUES, values: [5, null] }],
  ])(
    "on, with %s, a fit reads nothing rather than the measured data",
    (_, values) => {
      state().setData("seebeck", DATA);
      state().setInterpolationEnabled(true);
      state().finishInterpolation(
        values === undefined ? {} : { seebeck: values },
        [],
      );

      expect(measured()).toBeNull();
    },
  );

  test("new data drop values from the old data, and keep the switch on", () => {
    state().setData("seebeck", DATA);
    state().setInterpolationEnabled(true);
    state().finishInterpolation({ seebeck: VALUES }, ["hall"]);

    state().setData("seebeck", DATA);

    expect(state().interpolation).toMatchObject({
      enabled: true,
      values: {},
      failed: [],
    });
  });

  test("a change clears an old result, which was from other values", () => {
    state().fitEvent(state().fitRequested(), { type: "done", result: RESULT });

    state().setInterpolationEnabled(true);

    expect(state().fit).toEqual({ status: "idle" });
  });

  test("a failure of one file says so, and leaves the others", () => {
    state().setInterpolationEnabled(true);

    state().finishInterpolation({ seebeck: VALUES }, ["hall"], "message");

    expect(state().interpolation).toMatchObject({
      values: { seebeck: VALUES },
      failed: ["hall"],
      failure: "message",
      loading: false,
    });
  });

  test("while it waits for an answer, a fit reads nothing, as the values are old", () => {
    state().setData("seebeck", DATA);
    state().setInterpolationEnabled(true);
    state().finishInterpolation({ seebeck: VALUES }, []);
    expect(measured()).not.toBeNull();

    state().startInterpolation();

    expect(measured()).toBeNull();
  });

  test("stopping clears the wait, and leaves the rest", () => {
    state().setInterpolationEnabled(true);
    state().startInterpolation();

    state().stopInterpolation();

    expect(state().interpolation).toMatchObject({
      enabled: true,
      loading: false,
    });
  });

  test("an answer does not clear a fit's result", () => {
    state().setInterpolationEnabled(true);
    state().fitEvent(state().fitRequested(), { type: "done", result: RESULT });

    state().finishInterpolation({ seebeck: VALUES }, []);

    expect(state().fit.status).toBe("done");
  });
});

describe("parameters", () => {
  test("are kept per fit mode", () => {
    state().setParameter("dpb_s", "m_eff", 2, []);
    state().setParameter("dpb_s", "band_gap", 900, []);
    state().setParameter("dpb_s_rho", "m_eff", 3, []);

    expect(state().parameters).toEqual({
      dpb_s: { m_eff: 2, band_gap: 900 },
      dpb_s_rho: { m_eff: 3 },
    });
  });
});

describe("a fit's values", () => {
  const ITERATION = {
    type: "iteration" as const,
    iteration: 1,
    parameters: { m_eff: 2, band_gap: null },
  };

  test("go to its fit mode, and one that is not finite leaves the last", () => {
    state().setParameter("dpb_s", "band_gap", 900, []);
    state().setParameter("spb_s", "fermi_energy", 5, []);
    const run = state().fitRequested({ fitMode: "dpb_s", modes: [] });
    state().fitEvent(run, { type: "started" });

    state().fitEvent(run, ITERATION);

    expect(state().parameters).toEqual({
      dpb_s: { band_gap: 900, m_eff: 2 },
      spb_s: { fermi_energy: 5 },
    });
  });

  test("the last answer's go there too", () => {
    const run = state().fitRequested({ fitMode: "dpb_s", modes: [] });

    state().fitEvent(run, {
      type: "done",
      result: { ...RESULT, parameters: { m_eff: 3 } },
    });

    expect(state().parameters).toEqual({ dpb_s: { m_eff: 3 } });
    expect(state().fit.status).toBe("done");
  });

  test("with no fit mode named, stay out of the session", () => {
    const run = state().fitRequested();

    state().fitEvent(run, { type: "started" });
    state().fitEvent(run, ITERATION);

    expect(state().parameters).toEqual({});
  });

  test("of a run that was stopped do not count", () => {
    const run = state().fitRequested({ fitMode: "dpb_s", modes: [] });
    state().fitEvent(run, { type: "started" });
    state().fitStopped(run);

    state().fitEvent(run, ITERATION);

    expect(state().parameters).toEqual({});
    expect(state().fit.status).toBe("stopped");
  });
});

describe("a guess", () => {
  const MEASUREMENT = DATA.measurement;
  const APPLIED = {
    kind: "applied" as const,
    netRange: { min_temperature_k: 100, max_temperature_k: 400 },
    warnings: [],
  };

  test("writes to each mode it names, and keeps the rest", () => {
    state().setParameter("dpb_s", "A", 7, []);
    state().setParameter("spb_s", "fermi_energy", 5, []);

    state().guessApplied(
      [
        { fitMode: "dpb_s", values: { m_eff: 2 } },
        { fitMode: "dpb_s_rho", values: { m_eff: 2 } },
      ],
      APPLIED,
      "dpb",
      MEASUREMENT,
    );

    expect(state().parameters).toEqual({
      dpb_s: { A: 7, m_eff: 2 },
      dpb_s_rho: { m_eff: 2 },
      spb_s: { fermi_energy: 5 },
    });
  });

  test("clears an old result, and holds until new values or data", () => {
    state().setData("seebeck", DATA);
    state().fitEvent(state().fitRequested(), { type: "done", result: RESULT });

    state().guessApplied([], APPLIED, "dpb", MEASUREMENT);

    expect(state().fit.status).toBe("idle");
    expect(currentGuess(state())).toEqual(APPLIED);

    state().setParameter("dpb_s", "m_eff", 3, []);
    expect(currentGuess(state())).toBeNull();
  });

  test("one that changed nothing holds through new values, and not new data", () => {
    state().setData("seebeck", DATA);
    const outcome = { kind: "not_finite" as const, warnings: [] };

    state().guessFinished(outcome, "dpb", MEASUREMENT);
    state().setParameter("dpb_s", "m_eff", 3, []);
    expect(currentGuess(state())).toEqual(outcome);

    state().removeData("seebeck");
    expect(currentGuess(state())).toBeNull();
  });

  test("starting another ends the last, and an empty end leaves nothing", () => {
    state().guessFinished(
      { kind: "not_finite", warnings: [] },
      "dpb",
      MEASUREMENT,
    );

    state().guessStarted();
    expect(state().guessPending).toBe(true);
    expect(state().guess).toBeNull();

    state().guessDropped();
    expect(state().guessPending).toBe(false);
    expect(state().guess).toBeNull();
  });
});

describe("bounds of the user's", () => {
  const GAP = { lower: 500, upper: 1500 };

  test("belong to one mode, and null ends one of them", () => {
    state().setCustomBounds("dpb_s", "band_gap", GAP, []);
    state().setCustomBounds("dpb_s", "B", { lower: 0.95, upper: 1.05 }, []);
    state().setCustomBounds("spb_s", "fermi_energy", GAP, []);

    state().setCustomBounds("dpb_s", "B", null, []);

    expect(state().customBounds).toEqual({
      dpb_s: { band_gap: GAP },
      spb_s: { fermi_energy: GAP },
    });
  });

  test("clearing and a reset end those of that mode alone", () => {
    state().setCustomBounds("dpb_s", "band_gap", GAP, []);
    state().setCustomBounds("spb_s", "fermi_energy", GAP, []);
    state().setCustomBounds("dpb_s_rho", "band_gap", GAP, []);

    state().clearCustomBounds("dpb_s", []);
    expect(Object.keys(state().customBounds).sort()).toEqual([
      "dpb_s_rho",
      "spb_s",
    ]);

    state().resetParameters("spb_s", []);
    expect(Object.keys(state().customBounds)).toEqual(["dpb_s_rho"]);
  });

  test("a change ends the last result, not a fit that runs", () => {
    state().fitEvent(state().fitRequested(), {
      type: "done",
      result: { status: "converged" },
    } as never);
    state().setCustomBounds("dpb_s", "band_gap", GAP, []);
    expect(state().fit.status).toBe("idle");

    state().fitRequested();
    state().setCustomBounds("dpb_s", "band_gap", null, []);
    expect(state().fit.status).toBe("waiting");

    state().clearCustomBounds("dpb_s", []);
    expect(state().fit.status).toBe("waiting");
  });
});

describe("resetting parameters", () => {
  test("clears only that fit mode, and an old result, and counts", () => {
    state().setParameter("dpb_s", "m_eff", 2, []);
    state().setParameter("spb_s", "fermi_energy", 5, []);
    state().fitEvent(state().fitRequested(), { type: "done", result: RESULT });
    const before = state().parameterResets;

    state().resetParameters("dpb_s", []);

    expect(state().parameters).toEqual({ spb_s: { fermi_energy: 5 } });
    expect(state().fit.status).toBe("idle");
    expect(state().parameterResets).toBe(before + 1);
  });
});

describe("the slope of the band offset", () => {
  test("stays in another fit mode, and Reset clears it", () => {
    state().setSelection({ bandOffsetSlopeEvPerK: 2e-4 });
    state().setSelection({ fitMode: "dpb_s_rho" });
    expect(state().selection.bandOffsetSlopeEvPerK).toBe(2e-4);

    state().resetParameters("dpb_s_rho", []);
    expect(state().selection.bandOffsetSlopeEvPerK).toBeUndefined();
  });
});

describe("choosing a model", () => {
  const DPB = {
    fitMode: "dpb_s",
    scattering: null,
    band1Degeneracy: 2,
    band2Degeneracy: 3,
  };
  const SPB = {
    fitMode: "spb_s",
    scattering: null,
    band1Degeneracy: 1,
    band2Degeneracy: 1,
  };

  test("keeps the last model's settings and the range, and clears a result", () => {
    state().setSelection({ model: "dpb", ...DPB, minTemperatureK: 60 });
    state().fitEvent(state().fitRequested(), { type: "done", result: RESULT });

    state().chooseModel("spb", SPB);

    expect(state().selection).toMatchObject({
      model: "spb",
      fitMode: "spb_s",
      band2Degeneracy: 1,
      minTemperatureK: 60,
    });
    expect(state().savedModelSettings).toEqual({ dpb: DPB });
    expect(state().fit).toEqual({ status: "idle" });
  });

  test("choosing the same model changes nothing", () => {
    state().setSelection({ model: "dpb", ...DPB });

    state().chooseModel("dpb", SPB);

    expect(state().selection.fitMode).toBe("dpb_s");
    expect(state().savedModelSettings).toEqual({});
  });
});

describe("session values", () => {
  test("data keep their source, and removing one leaves the others", () => {
    state().setData("seebeck", DATA);
    state().setData("hall", DATA);

    state().removeData("seebeck");

    expect(state().data).toEqual({ hall: DATA });
    expect(state().data.hall?.source).toEqual({
      kind: "demo",
      messageKey: "demo_dataset.synthetic",
    });
  });

  test("a selection changes only what it names", () => {
    state().setSelection({ model: "dpb" });
    state().setSelection({ fitMode: "dpb_s" });

    expect(state().selection).toMatchObject({
      model: "dpb",
      fitMode: "dpb_s",
      band1Degeneracy: 1,
    });
  });

  test("each store is separate", () => {
    state().setParameter("dpb_s", "m_eff", 2, []);

    expect(createSessionStore().getState().parameters).toEqual({});
  });

  test("nothing is written to browser storage", () => {
    const writes: string[] = [];
    const storage = {
      setItem: (key: string) => writes.push(key),
      getItem: () => null,
      removeItem: () => undefined,
    };
    Object.assign(globalThis, {
      localStorage: storage,
      sessionStorage: storage,
    });

    const fresh = createSessionStore();
    fresh.getState().setData("seebeck", DATA);
    fresh.getState().setParameter("dpb_s", "m_eff", 2, []);

    expect(writes).toEqual([]);
  });
});

describe("the start of a fit", () => {
  const APPLIED = {
    kind: "applied" as const,
    netRange: { min_temperature_k: 300, max_temperature_k: 800 },
    warnings: [],
  };
  const SETTINGS = {
    fitMode: null,
    scattering: null,
    band1Degeneracy: 1,
    band2Degeneracy: 1,
  };

  const guessed = () => {
    state().setData("seebeck", DATA);
    state().chooseModel("dpb", SETTINGS);
    state().guessApplied(
      [{ fitMode: "dpb_s", values: { m_eff: 2 } }],
      APPLIED,
      "dpb",
      DATA.measurement,
    );
  };

  test("names the net whose guess it starts from", () => {
    guessed();
    state().fitRequested({ fitMode: "dpb_s", modes: [] });
    expect(state().fitStartNet).toEqual(APPLIED.netRange);
  });

  test("a numerical SPB start has no neural network range", () => {
    state().setData("seebeck", DATA);
    state().chooseModel("spb", SETTINGS);
    state().guessApplied(
      [{ fitMode: "spb_s", values: { band_mass: -1.7, fermi_energy: -700 } }],
      { kind: "applied", warnings: [] },
      "spb",
      DATA.measurement,
    );
    state().fitRequested({ fitMode: "spb_s", modes: [] });
    expect(state().fitStartNet).toBeNull();
  });

  test("an edit after the guess makes the values the user's", () => {
    guessed();
    state().setParameter("dpb_s", "m_eff", 3, []);
    state().fitRequested({ fitMode: "dpb_s", modes: [] });
    expect(state().fitStartNet).toBeNull();
  });

  test("a reset makes them the defaults", () => {
    guessed();
    state().resetParameters("dpb_s", []);
    state().fitRequested({ fitMode: "dpb_s", modes: [] });
    expect(state().fitStartNet).toBeNull();
  });

  test("a fit of another model did not start from it", () => {
    guessed();
    state().chooseModel("spb", SETTINGS);
    state().fitRequested({ fitMode: "spb_s", modes: [] });
    expect(state().fitStartNet).toBeNull();
  });

  test("each fit says its own start", () => {
    guessed();
    state().fitRequested({ fitMode: "dpb_s", modes: [] });
    state().setParameter("dpb_s", "m_eff", 3, []);
    state().fitRequested({ fitMode: "dpb_s", modes: [] });
    expect(state().fitStartNet).toBeNull();
  });
});

test("a fit keeps the values it started from", () => {
  state().fitRequested({
    fitMode: "dpb_s",
    modes: [],
    start: { m_eff: 1.5, band_gap: 900 },
  });
  expect(state().fitStartValues).toEqual({ m_eff: 1.5, band_gap: 900 });
  state().fitRequested({ fitMode: "dpb_s", modes: [] });
  expect(state().fitStartValues).toBeNull();
});

describe("a doubt about a unit", () => {
  const doubted: SessionData = {
    ...DATA,
    unitDoubts: [{ code: "implausible_magnitude", direction: "above" }],
  };

  test("is open until the user confirms the values", () => {
    expect(hasOpenUnitDoubt(undefined)).toBe(false);
    expect(hasOpenUnitDoubt(DATA)).toBe(false);
    expect(hasOpenUnitDoubt({ ...DATA, unitDoubts: [] })).toBe(false);
    expect(hasOpenUnitDoubt(doubted)).toBe(true);
    expect(hasOpenUnitDoubt({ ...doubted, unitConfirmed: true })).toBe(false);
  });

  test("is confirmed for one quantity only, and new data need confirming again", () => {
    state().setData("seebeck", doubted);
    state().setData("hall", doubted);

    state().confirmUnit("seebeck");

    expect(hasOpenUnitDoubt(state().data.seebeck)).toBe(false);
    expect(hasOpenUnitDoubt(state().data.hall)).toBe(true);
    state().setData("seebeck", doubted);
    expect(hasOpenUnitDoubt(state().data.seebeck)).toBe(true);
  });

  test("cannot be confirmed for data that are not there", () => {
    state().confirmUnit("resistivity");
    expect(state().data.resistivity).toBeUndefined();
  });
});

describe("earlier runs", () => {
  const fitTo = (mode: string, values: Record<string, number>) => {
    const run = state().fitRequested({
      fitMode: mode,
      modes: [],
      start: { m_eff: 1 },
    });
    state().fitEvent(run, { type: "started" });

    return () => {
      state().fitEvent(run, {
        type: "done",
        result: { ...RESULT, parameters: values },
      });
    };
  };

  test("clearing results drops the result and the runs, and keeps the data and values", () => {
    state().setData("seebeck", DATA);
    state().setSelection({
      model: "dpb",
      fitMode: "dpb_s",
      scattering: "acPh",
    });
    fitTo("dpb_s", { m_eff: 0.5 })();
    // Without the data, the earlier runs stay, which is what Clear results is for.
    state().removeData("seebeck");
    expect(state().runs).toHaveLength(1);
    state().setData("seebeck", DATA);
    fitTo("dpb_s", { m_eff: 0.6 })();
    expect(state().fit.status).toBe("done");

    state().clearResults();
    expect(state().fit.status).toBe("idle");
    expect(state().runs).toHaveLength(0);
    expect(state().restored).toBeNull();
    expect(state().data.seebeck).toBe(DATA);
    expect(state().parameters.dpb_s?.m_eff).toBe(0.6);
  });

  test("clearing results leaves a fit on its way", () => {
    state().setData("seebeck", DATA);
    state().setSelection({
      model: "dpb",
      fitMode: "dpb_s",
      scattering: "acPh",
    });
    fitTo("dpb_s", { m_eff: 0.5 });
    const running = state().fit;
    state().clearResults();
    expect(state().fit).toBe(running);
  });

  test("each finished fit is kept, with what it was asked and what it found", () => {
    state().setData("seebeck", DATA);
    state().setSelection({
      model: "dpb",
      fitMode: "dpb_s",
      scattering: "acPh",
    });
    fitTo("dpb_s", { m_eff: 0.5 })();
    const [first] = state().runs;
    expect(first).toMatchObject({
      number: 1,
      selection: { scattering: "acPh" },
      start: { m_eff: 1 },
      result: { parameters: { m_eff: 0.5 } },
    });
    // The session's own data object, which the store never changes in place.
    expect(first?.data).toBe(state().data);
    expect(first?.parameters.m_eff).toBe(0.5);
  });

  test("a run keeps what it was asked with, though the session changed while it ran", () => {
    state().setData("seebeck", DATA);
    state().setSelection({
      model: "dpb",
      fitMode: "dpb_s",
      scattering: "acPh",
    });
    state().setCustomBounds(
      "dpb_s",
      "band_gap",
      { lower: 500, upper: 1500 },
      [],
    );
    const asked = state().data;
    const finish = fitTo("dpb_s", { m_eff: 0.5 });
    state().setSelection({ scattering: "dis" });
    state().setData("seebeck", { ...DATA, extrapolated: true });
    state().setCustomBounds("dpb_s", "band_gap", null, []);
    state().setHeld("dpb_s", "m_eff", true, []);
    finish();
    const [run] = state().runs;
    expect(run?.selection.scattering).toBe("acPh");
    expect(run?.data).toBe(asked);
    expect(run?.customBounds).toEqual({
      band_gap: { lower: 500, upper: 1500 },
    });
    expect(run?.held).toEqual([]);
  });

  test("a fit stopped, or of an older run, adds no run", () => {
    state().setSelection({ model: "dpb", fitMode: "dpb_s" });
    const old = state().fitRequested({ fitMode: "dpb_s", modes: [] });
    state().fitEvent(old, { type: "started" });
    state().fitStopped(old);
    state().fitEvent(old, { type: "done", result: RESULT });
    const newer = state().fitRequested({ fitMode: "dpb_s", modes: [] });
    state().fitEvent(old, { type: "done", result: RESULT });
    expect(state().runs).toHaveLength(0);
    state().fitEvent(newer, { type: "done", result: RESULT });
    expect(state().runs).toHaveLength(1);
  });

  test("a restored session starts with no runs", () => {
    state().setSelection({ model: "dpb", fitMode: "dpb_s" });
    fitTo("dpb_s", { m_eff: 0.5 })();
    state().restoreSession(
      {
        dataMode: "separate",
        data: {},
        singleFile: null,
        otherSource: null,
        chartPanels: state().chartPanels,
        savedModelSettings: {},
        selection: state().selection,
        parameters: {},
        customBounds: {},
        held: {},
        interpolationEnabled: false,
        fitStart: { values: null, net: null, numerical: false },
        result: null,
        request: null,
      },
      {
        saved: "x",
        appVersion: "1",
        fitCoreVersion: null,
        serverCoreVersion: null,
      },
    );
    expect(state().runs).toEqual([]);
  });

  test("a change of values ends the current result, not the runs", () => {
    state().setSelection({ model: "dpb", fitMode: "dpb_s" });
    fitTo("dpb_s", { m_eff: 0.5 })();
    state().setParameter("dpb_s", "m_eff", 2, []);
    expect(state().fit.status).toBe("idle");
    expect(state().runs).toHaveLength(1);
    expect(state().runs[0]?.parameters.m_eff).toBe(0.5);
  });

  test("a failed fit is not a run, and only the last ten are kept", () => {
    state().setSelection({ model: "dpb", fitMode: "dpb_s" });
    const failed = state().fitRequested({ fitMode: "dpb_s", modes: [] });
    state().fitEvent(failed, {
      type: "done",
      result: { ...RESULT, status: "failed" },
    });
    expect(state().runs).toHaveLength(0);
    for (let i = 0; i < 12; i += 1) {
      fitTo("dpb_s", { m_eff: i })();
    }
    expect(state().runs.map(({ number }) => number)).toEqual([
      3, 4, 5, 6, 7, 8, 9, 10, 11, 12,
    ]);
  });
});

test("ionized S-only manual B and rho held B survive mode switches independently", async () => {
  const { MODELS } = await import("@e2e/support/models");
  const { parameterValues, visibleParameters } =
    await import("@entities/fit-model/@x/session");
  const descriptions = MODELS.models as Schema<"ModelResponse">[];
  const dpb = descriptions.find((model) => model.id === "dpb");

  if (!dpb) {
    throw new Error("Missing DPB fixture");
  }
  const s = dpb.fit_modes.find((mode) => mode.id === "dpb_s");
  const rho = dpb.fit_modes.find((mode) => mode.id === "dpb_s_rho");
  const b = rho?.parameters.find((parameter) => parameter.name === "B");

  if (!s || !rho || !b) {
    throw new Error("Missing DPB mode fixture");
  }
  const structural = {
    ...s,
    parameter_overrides: {
      ionized: [
        {
          ...b,
          role: "fixed" as const,
          fit_bounds: null,
          bounds_editable: false,
        },
      ],
    },
  };
  state().setSelection({
    model: "dpb",
    parameterization: "explicit_density_v1",
    fitMode: "dpb_s",
    scattering: "ionized",
  });
  state().setParameter("dpb_s", "B", 9, []);
  state().chooseFitMode({ fitMode: "dpb_s_rho" }, structural, rho);
  expect(
    parameterValues(rho, state().parameters.dpb_s_rho, state().selection).B,
  ).toBe(1);
  state().setParameter("dpb_s_rho", "B", 4, []);
  state().setHeld("dpb_s_rho", "B", true, []);
  state().chooseFitMode({ fitMode: "dpb_s" }, rho, structural);
  expect(
    parameterValues(structural, state().parameters.dpb_s, state().selection).B,
  ).toBe(9);
  expect(
    visibleParameters(structural, "ionized").find((p) => p.name === "B")?.role,
  ).toBe("fixed");
  state().chooseFitMode({ fitMode: "dpb_s_rho" }, structural, rho);
  expect(state().parameters.dpb_s_rho?.B).toBe(4);
  expect(state().held.dpb_s_rho).toContain("B");
});

test("mixed transport drafts and controls survive S-only and scattering switches", async () => {
  const { MODELS } = await import("@e2e/support/models");
  const { visibleParameters } = await import("@entities/fit-model/@x/session");
  const descriptions = MODELS.models as Schema<"ModelResponse">[];
  const dpb = descriptions.find(({ id }) => id === "dpb");
  const registryS = dpb?.fit_modes.find(({ id }) => id === "dpb_s");
  const rho = dpb?.fit_modes.find(({ id }) => id === "dpb_s_rho");

  if (!registryS || !rho) {
    throw new Error("Missing DPB modes");
  }
  // As the explicit description gives S-only: B, C and D of S + ρ, fixed at the entered values.
  const s = {
    ...registryS,
    parameter_overrides: {
      acPhDis: rho.parameters
        .filter(({ name }) => ["B", "C", "D"].includes(name))
        .map((parameter) => ({
          ...parameter,
          role: "fixed" as const,
          core_range: {
            minimum: 0,
            maximum: 10000,
            step: 0.0001,
            default: parameter.name === "B" ? 1 : 0,
          },
          fit_bounds: null,
          bounds_editable: false,
        })),
    },
  };
  state().setSelection({
    model: "dpb",
    parameterization: "explicit_fermi_v1",
    scattering: "acPhDis",
    fitMode: rho.id,
  });
  // Inside the fixture's S + ρ ranges, so the values carry both ways.
  state().setParameters(rho.id, { A: 2000, B: 1.05, C: 1.2, D: 1.4 }, [], []);
  state().setCustomBounds(rho.id, "C", { lower: 1, upper: 2 }, []);
  state().setHeld(rho.id, "C", true, []);
  state().setHeld(rho.id, "D", true, []);
  state().chooseFitMode({ fitMode: s.id }, rho, s);
  // S-only sets C and D, so they have no hold of their own there.
  expect(
    visibleParameters(s, state().selection.scattering)
      .filter(({ name }) => name === "C" || name === "D")
      .map(({ role }) => role),
  ).toEqual(["fixed", "fixed"]);
  expect(state().held[s.id] ?? []).toEqual([]);
  expect(state().parameters[s.id]).toMatchObject({ C: 1.2, D: 1.4 });
  state().setSelection({ scattering: "ionized" });
  expect(visibleParameters(s, "ionized").map(({ name }) => name)).not.toContain(
    "C",
  );
  state().setSelection({ scattering: "acPhDis" });
  state().chooseFitMode({ fitMode: rho.id }, s, rho);
  expect(state().parameters[rho.id]).toMatchObject({
    A: 2000,
    B: 1.05,
    C: 1.2,
    D: 1.4,
  });
  expect(state().customBounds[rho.id]?.C).toEqual({ lower: 1, upper: 2 });
  expect([...(state().held[rho.id] ?? [])].sort()).toEqual(["C", "D"]);
});

describe("setParameters", () => {
  test("values named replaceable stay open to an automatic estimate, the rest count as typed", () => {
    state().setParameters(
      "spb_s",
      { band_mass: 1, fermi_energy: -100 },
      ["band_mass"],
      [],
    );
    expect(state().guessedParameters.spb_s).toEqual({ band_mass: 1 });
    state().setParameters(
      "spb_s",
      { band_mass: 1, fermi_energy: -100 },
      [],
      [],
    );
    expect(state().guessedParameters.spb_s).toBeUndefined();
  });
});

describe("values a fit writes", () => {
  test("are the fit's, open to the next estimate; a typed value it left stays typed", () => {
    state().setSelection({ fitMode: "dpb_s" });
    state().setParameter("dpb_s", "band_gap", 500, []);
    state().setParameter("dpb_s", "m_eff", 3, []);
    const run = state().fitRequested({ fitMode: "dpb_s", modes: [] });
    state().fitEvent(run, { type: "started" });
    state().fitEvent(run, {
      type: "done",
      result: { ...RESULT, parameters: { m_eff: 1, band_gap: 500 } },
    });
    expect(state().guessedParameters.dpb_s).toEqual({ m_eff: 1 });
  });

  test("a typed value the fit moved is the fit's, also from a stopped fit's iteration", () => {
    state().setSelection({ fitMode: "dpb_s" });
    state().setParameter("dpb_s", "band_gap", 500, []);
    const run = state().fitRequested({ fitMode: "dpb_s", modes: [] });
    state().fitEvent(run, { type: "started" });
    state().fitEvent(run, {
      type: "iteration",
      iteration: 1,
      parameters: { band_gap: 480 },
    } as never);
    state().fitStopped(run);
    expect(state().guessedParameters.dpb_s).toEqual({ band_gap: 480 });
  });
});

describe("a parameter's value, bounds and hold follow the user across a model's modes", () => {
  interface Spec {
    value: number;
    role?: "fitted" | "fixed";
    heldByDefault?: boolean;
    range?: readonly [number, number];
  }
  const mode = (
    id: string,
    specs: Record<string, number | Spec>,
  ): Schema<"FitModeResponse"> =>
    ({
      id,
      scattering: [],
      default_scattering: null,
      parameters: Object.entries(specs).map(([name, spec]) => {
        const {
          value,
          role = "fitted",
          heldByDefault = false,
          range: [minimum, maximum] = [-1e6, 1e6],
        } = typeof spec === "number" ? { value: spec } : spec;

        return {
          name,
          role,
          bounds_editable: role === "fitted",
          held_by_default: heldByDefault,
          core_range: { minimum, maximum, step: 1, default: value },
        };
      }),
    }) as unknown as Schema<"FitModeResponse">;
  const fixed = (value: number): Spec => ({ value, role: "fixed" });
  // As explicit DPB: S-only (B) sets C and has no A; S + ρ (A) and S + ρ + R_H (H) fit both.
  const B = mode("dpb_s", { fermi_energy: -100, C: fixed(0) });
  const A = mode("dpb_s_rho", { fermi_energy: -100, A: 4e4, C: 0 });
  const H = mode("dpb_s_rho_rh", { fermi_energy: -100, A: 4e4, C: 0 });
  const MODES = [B, A, H];
  const go = (
    from: Schema<"FitModeResponse">,
    to: Schema<"FitModeResponse">,
  ) => {
    state().chooseFitMode({ fitMode: to.id }, from, to);
  };
  const bounds = { lower: 1, upper: 2 };

  beforeEach(() => {
    state().setSelection({ model: "dpb", fitMode: A.id });
  });

  test("a hold released in another mode stays released after a mode that sets it", () => {
    state().setHeld(A.id, "C", true, MODES);
    go(A, H);
    state().setHeld(H.id, "C", false, MODES);
    go(H, B);
    go(B, A);

    expect(state().held[A.id]).toEqual([]);
    expect(state().held[H.id]).toEqual([]);
  });

  test("holds and bounds survive a mode that sets the parameter", () => {
    state().setHeld(A.id, "C", true, MODES);
    state().setCustomBounds(A.id, "C", bounds, MODES);
    go(A, B);
    go(B, A);

    expect(state().held[A.id]).toEqual(["C"]);
    expect(state().customBounds[A.id]).toEqual({ C: bounds });
  });

  test("bounds cleared in one mode stay cleared after a mode that sets the parameter", () => {
    state().setCustomBounds(A.id, "C", bounds, MODES);
    go(A, H);
    expect(state().customBounds[H.id]).toEqual({ C: bounds });
    state().setCustomBounds(H.id, "C", null, MODES);
    go(H, B);
    go(B, A);
    expect(state().customBounds[A.id]).toEqual({});

    state().setCustomBounds(A.id, "C", bounds, MODES);
    state().setCustomBounds(A.id, "A", bounds, MODES);
    state().clearCustomBounds(H.id, MODES);
    expect(state().customBounds[A.id]).toEqual({});
  });

  test("a value stands in every mode that has it, also past a mode without it", () => {
    state().setParameter(H.id, "A", 5e4, MODES);
    state().setParameter(B.id, "C", 1.5, MODES);
    go(A, B);
    go(B, A);

    expect(state().parameters[A.id]).toMatchObject({ A: 5e4, C: 1.5 });
    expect(state().parameters[H.id]).toMatchObject({ A: 5e4, C: 1.5 });
    expect(state().parameters[B.id]).toMatchObject({ C: 1.5 });
    expect(state().parameters[B.id]).not.toHaveProperty("A");
  });

  // As H, but A only up to 10⁴.
  const narrowH = mode("dpb_s_rho_rh", {
    fermi_energy: -100,
    A: { value: 4e3, range: [0, 1e4] },
    C: 0,
  });

  test("a mode takes no value outside its range, and no hold or bounds it does not fit", () => {
    state().setParameter(A.id, "A", 5e3, [A, narrowH]);
    state().setParameter(A.id, "A", 5e4, [A, narrowH]);
    expect(state().parameters[A.id]).toMatchObject({ A: 5e4 });
    expect(state().parameters[narrowH.id]).toEqual({ A: 5e3 });

    state().setHeld(A.id, "C", true, MODES);
    state().setCustomBounds(A.id, "C", bounds, MODES);
    expect(state().held[B.id]).toBeUndefined();
    expect(state().customBounds[B.id]).toBeUndefined();
    expect(state().held[H.id]).toEqual(["C"]);
  });

  const fitIn = (
    fitted: Schema<"FitModeResponse">,
    modes: readonly Schema<"FitModeResponse">[],
  ) => {
    const run = state().fitRequested({ fitMode: fitted.id, modes });
    state().fitEvent(run, { type: "started" });

    return run;
  };
  const fitted = { fermi_energy: -80, A: 5e4, C: 1.2 };

  test("a fit's values stand in every mode that has them, also past a mode without one", () => {
    state().setParameter(A.id, "C", 0.5, MODES);
    state().fitEvent(fitIn(A, MODES), {
      type: "done",
      result: { ...RESULT, parameters: fitted },
    });
    go(A, B);
    go(B, H);

    expect(state().parameters[H.id]).toMatchObject(fitted);
    expect(state().parameters[B.id]).toEqual({ fermi_energy: -80, C: 1.2 });
    // As in the fitted mode, the next estimate may replace them.
    expect(state().guessedParameters[H.id]).toEqual(fitted);
    expect(state().guessedParameters[B.id]).toEqual({
      fermi_energy: -80,
      C: 1.2,
    });
  });

  test("the values a Stop keeps stand in every mode that has them", () => {
    const run = fitIn(A, MODES);
    state().fitEvent(run, {
      type: "iteration",
      iteration: 1,
      parameters: fitted,
      chi2: 1,
      stage: "all",
      start: "start",
      elapsed_s: 0.1,
    });
    state().fitEvent(run, {
      type: "iteration",
      iteration: 2,
      parameters: { ...fitted, A: 6e4 },
      chi2: 5,
      stage: "all",
      start: "start",
      elapsed_s: 0.2,
    });
    state().fitStopped(run);

    expect(state().parameters[A.id]).toMatchObject(fitted);
    expect(state().parameters[H.id]).toMatchObject(fitted);
    expect(state().guessedParameters[H.id]).toEqual(fitted);
  });

  test("a fit changes no hold or bounds, here or in the other modes", () => {
    state().setHeld(A.id, "C", true, MODES);
    state().setCustomBounds(A.id, "A", bounds, MODES);
    const { held, customBounds } = state();
    state().fitEvent(fitIn(A, MODES), {
      type: "done",
      result: { ...RESULT, parameters: fitted, held: ["C"] },
    });

    expect(state().held).toBe(held);
    expect(state().customBounds).toBe(customBounds);
  });

  test("a mode keeps its value where a fitted one is outside its range", () => {
    state().setParameter(A.id, "A", 5e3, [A, narrowH]);
    state().fitEvent(fitIn(A, [A, narrowH]), {
      type: "done",
      result: { ...RESULT, parameters: fitted },
    });

    expect(state().parameters[A.id]).toMatchObject({ A: 5e4 });
    expect(state().parameters[narrowH.id]).toEqual({
      A: 5e3,
      fermi_energy: -80,
      C: 1.2,
    });
    expect(state().guessedParameters[narrowH.id]).toEqual({
      fermi_energy: -80,
      C: 1.2,
    });
  });

  test("values worked out for a mode reach the others, open to an estimate as there", () => {
    state().setParameter(A.id, "C", 0.5, MODES);
    state().setParameters(
      A.id,
      { ...state().parameters[A.id], fermi_energy: -60 },
      ["fermi_energy"],
      MODES,
    );

    expect(state().parameters[H.id]).toEqual({ C: 0.5, fermi_energy: -60 });
    expect(state().guessedParameters[H.id]).toEqual({ fermi_energy: -60 });
    expect(state().guessedParameters[A.id]).toEqual({ fermi_energy: -60 });
  });

  test("Reset clears the parameters of its mode in the others too", () => {
    state().setParameter(A.id, "C", 1.5, MODES);
    state().setHeld(A.id, "C", true, MODES);
    state().setCustomBounds(A.id, "C", bounds, MODES);
    state().resetParameters(H.id, MODES);

    expect(state().parameters[A.id]).toEqual({});
    expect(state().parameters[B.id]).toEqual({});
    expect(state().held[A.id]).toEqual([]);
    expect(state().customBounds[A.id]).toEqual({});
  });

  test("a mode with no holds of its own starts from its defaults, which a change keeps", () => {
    const kaneS = mode("kane_s_rho", {
      kane_gap: { value: 0.3, heldByDefault: true },
      A: 4e4,
    });
    const kaneHall = mode("kane_s_rho_rh", {
      kane_gap: { value: 0.3, heldByDefault: true },
      A: 4e4,
    });
    const kane = [kaneS, kaneHall];
    state().setHeld(kaneS.id, "A", true, kane);
    expect(state().held[kaneHall.id]).toEqual(["kane_gap", "A"]);

    state().setHeld(kaneHall.id, "kane_gap", false, kane);
    expect(state().held[kaneS.id]).toEqual(["A"]);

    state().resetParameters(kaneHall.id, kane);
    expect(state().held[kaneHall.id]).toBeUndefined();
    expect(state().held[kaneS.id]).toEqual(["kane_gap"]);
  });

  test("a converted session keeps each DPB mode's own archived controls", () => {
    state().setSelection({
      legacySource: "desktop",
      parameterization: "explicit_fermi_v1",
    });
    state().setHeld(A.id, "C", true, MODES);
    state().setParameter(A.id, "C", 1.5, MODES);
    state().setParameter(A.id, "fermi_energy", -50, MODES);

    expect(state().held[H.id]).toBeUndefined();
    expect(state().parameters[H.id]).toEqual({ fermi_energy: -50 });
  });

  test("a saved and opened session goes on as it was", async () => {
    const { readSessionFile, restoredSession, sessionFile } =
      await import("./session-file");
    state().setHeld(A.id, "C", true, MODES);
    state().setCustomBounds(A.id, "C", bounds, MODES);
    state().setParameter(A.id, "A", 5e4, MODES);
    go(A, H);
    state().setHeld(H.id, "C", false, MODES);
    const saved = JSON.stringify(
      await sessionFile(
        state(),
        { appVersion: "1", apiVersion: null, saved: "2026-12-22T00:00:00Z" },
        () => null,
      ),
    );
    const read = await readSessionFile(saved);

    if (!("session" in read)) {
      throw new Error(read.problem);
    }
    const before = state();
    store = createSessionStore();
    state().restoreSession(restoredSession(read.session.content), {
      saved: read.session.saved,
      appVersion: read.session.appVersion,
      fitCoreVersion: null,
      serverCoreVersion: null,
    });
    expect(state().held).toEqual(before.held);
    expect(state().customBounds).toEqual(before.customBounds);
    expect(state().parameters).toEqual(before.parameters);

    go(H, B);
    go(B, A);
    expect(state().held[A.id]).toEqual([]);
    expect(state().customBounds[A.id]).toEqual({ C: bounds });
    expect(state().parameters[A.id]).toMatchObject({ A: 5e4 });
  });
});
