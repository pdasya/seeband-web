// @vitest-environment node
import { describe, expect, test } from "vitest";

import type { LiveCalc, LiveCurves } from "@entities/session";
import { ApiError } from "@shared/api";

import { panelStatus } from "./panel-status";

const drawn = {
  result: {},
  busy: false,
  error: null,
} as unknown as LiveCalc;
const failed = new ApiError(422, "calculation_failed", "no result");

const status = (measured: Partial<LiveCalc>, fitting = false) =>
  panelStatus({
    tab: "seebeck",
    mode: undefined,
    data: {},
    view: { curves: [{}] } as unknown as Parameters<
      typeof panelStatus
    >[0]["view"],
    live: { measured: { ...drawn, ...measured } } as LiveCurves,
    derived: { result: null, busy: false, error: null },
    sweepTab: false,
    fitting,
  });

describe("a chart's curves against the current values", () => {
  test("of the current values, they show in full and can be saved", () => {
    expect(status({})).toMatchObject({ behind: false, outdated: false });
  });

  test("with an answer due, they cannot be saved, and pale once it is late", () => {
    expect(status({ behind: true })).toMatchObject({
      behind: true,
      outdated: false,
    });
    expect(status({ behind: true, outdated: true }).outdated).toBe(true);
  });

  test("during a fit they cannot be saved, and only a failure makes them pale", () => {
    expect(status({ behind: true, outdated: true }, true)).toMatchObject({
      behind: true,
      outdated: false,
    });
    expect(status({ outdated: true, error: failed }, true).outdated).toBe(true);
    expect(status({}, true).behind).toBe(true);
  });
});
