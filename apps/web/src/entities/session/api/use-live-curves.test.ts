// @vitest-environment node
import { describe, expect, test } from "vitest";

import { ApiError, type Schema } from "@shared/api";

import {
  derivedAsked,
  NO_DERIVED,
  withBatchAnswer,
  withBatchFailure,
  withSentRmse,
} from "./use-live-curves";

const answer = {
  temperature_k: [100],
  curves: {},
  known_issues: [],
  rmse: {
    seebeck: { value: 1, unit: "uV/K" },
    resistivity: { value: 2, unit: "%" },
  },
  issues: [
    { scope: "rmse", quantity: "resistivity", temperature_k: [100], code: "x" },
    {
      scope: "curve",
      quantity: "hall_m3_per_c",
      temperature_k: [100],
      code: "y",
    },
  ],
} as unknown as Schema<"CalcResponse">;

test("an answer keeps only the RMSE of the measurements the current request sends", () => {
  const kept = withSentRmse(answer, new Set(["seebeck"]));
  expect(Object.keys(kept?.rmse ?? {})).toEqual(["seebeck"]);
  // RMSE issues of removed data go too; curve issues stay.
  expect(kept?.issues?.map((issue) => issue.scope)).toEqual(["curve"]);
});

test("an answer for the same measurements is kept as it is", () => {
  expect(withSentRmse(answer, new Set(["seebeck", "resistivity"]))).toBe(
    answer,
  );
  expect(withSentRmse(null, new Set())).toBeNull();
});

const BATCH: Schema<"CalcBatchRequest"> = {
  model: "dpb",
  fit_mode: "dpb_s_rho",
  scattering: "acPh",
  parameters: { m_eff: 1 },
  min_temperature_k: 1,
  max_temperature_k: 800,
  measurements: {},
  extrapolated: false,
  kinds: ["thermal_conductivity", "power_factor"],
};
const sent = JSON.stringify(BATCH);
const asked = derivedAsked(BATCH);
const curve = (value: number) =>
  ({
    temperature_k: [100],
    curves: { x: [value] },
    known_issues: [],
    rmse: {},
  }) as unknown as Schema<"CalcResponse">;
const both = (first: number, second: number): Schema<"CalcBatchResponse"> => ({
  results: [
    { kind: "thermal_conductivity", status: 200, result: curve(first) },
    { kind: "power_factor", status: 200, result: curve(second) },
  ],
});

describe("a batch of derived curves", () => {
  test("asks for each kind as a request of its own, and for no other", () => {
    expect(JSON.parse(asked.kinds.thermal_conductivity.body ?? "")).toEqual({
      ...BATCH,
      kinds: undefined,
      kind: "thermal_conductivity",
    });
    expect(asked.kinds.power_factor.scope).toContain("power_factor");
    expect(asked.kinds.lorenz_number).toEqual({ body: null, scope: null });
    expect(derivedAsked(null).batch).toBeNull();
  });

  test("gives each kind its own answer, settled for its own request", () => {
    const answers = withBatchAnswer(NO_DERIVED, both(1, 2), sent, 5);

    expect(answers.thermal_conductivity).toMatchObject({
      result: curve(1),
      resultScope: asked.kinds.thermal_conductivity.scope,
      settled: asked.kinds.thermal_conductivity.body,
      changedAtMs: 5,
    });
    expect(answers.power_factor.result).toEqual(curve(2));
    expect(answers.lorenz_number).toBe(NO_DERIVED.lorenz_number);
  });

  test("a kind that fails leaves the others, and keeps its last curve", () => {
    const before = withBatchAnswer(NO_DERIVED, both(1, 2), sent, 5);
    const moved = JSON.stringify({ ...BATCH, parameters: { m_eff: 2 } });
    const answers = withBatchAnswer(
      before,
      {
        results: [
          {
            kind: "thermal_conductivity",
            status: 422,
            error: { code: "calculation_failed", message: "m", details: [] },
          },
          { kind: "power_factor", status: 200, result: curve(3) },
        ],
      },
      moved,
      6,
    );

    expect(answers.thermal_conductivity.result).toEqual(curve(1));
    expect(answers.thermal_conductivity.error).toMatchObject({
      status: 422,
      code: "calculation_failed",
    });
    expect(answers.power_factor.result).toEqual(curve(3));
  });

  test("a kind already answered for the same values keeps its answer", () => {
    const before = withBatchAnswer(NO_DERIVED, both(1, 2), sent, 5);

    // As when another tab adds a kind to the same values.
    expect(withBatchAnswer(before, both(1, 2), sent, 7)).toBe(before);
  });

  test("a failure of the whole batch reaches each kind not yet answered", () => {
    const error = new ApiError(429, "client_calc_limit", "m", [], 1);
    const answers = withBatchFailure(NO_DERIVED, error, null, sent);

    expect(answers.power_factor).toMatchObject({ error, settled: null });
    expect(answers.lorenz_number).toBe(NO_DERIVED.lorenz_number);

    const before = withBatchAnswer(NO_DERIVED, both(1, 2), sent, 5);
    expect(withBatchFailure(before, error, sent, sent)).toEqual(before);
  });
});
