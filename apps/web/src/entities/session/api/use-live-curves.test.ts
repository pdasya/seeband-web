// @vitest-environment node
import { describe, expect, test } from "vitest";

import { ApiError, type Schema, UNEXPECTED_RESPONSE } from "@shared/api";

import {
  batchToSend,
  derivedAsked,
  type LiveCalc,
  NO_DERIVED,
  withBatchAnswer,
  withBatchFailure,
  withRmseOf,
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

  test("a kind sent but missing from the answer settles with an error", () => {
    const answers = withBatchAnswer(
      NO_DERIVED,
      { results: [{ kind: "power_factor", status: 200, result: curve(2) }] },
      sent,
      5,
    );

    expect(answers.thermal_conductivity).toMatchObject({
      result: null,
      settled: asked.kinds.thermal_conductivity.body,
      errorScope: asked.kinds.thermal_conductivity.scope,
    });
    expect(answers.thermal_conductivity.error).toMatchObject({
      code: UNEXPECTED_RESPONSE,
    });
    expect(answers.power_factor.result).toEqual(curve(2));
  });

  test("an item of a kind not sent is left out, and of a repeated kind the first counts", () => {
    const answers = withBatchAnswer(
      NO_DERIVED,
      {
        results: [
          { kind: "lorenz_number", status: 200, result: curve(9) },
          { kind: "measured", status: 200, result: curve(9) },
          { kind: "power_factor", status: 200, result: curve(2) },
          { kind: "thermal_conductivity", status: 200, result: curve(1) },
          { kind: "power_factor", status: 200, result: curve(8) },
        ],
      },
      sent,
      5,
    );

    expect(answers.lorenz_number).toBe(NO_DERIVED.lorenz_number);
    expect(answers.power_factor.result).toEqual(curve(2));
    expect(answers.thermal_conductivity.result).toEqual(curve(1));
  });

  test("an item with neither its result nor its error counts as no answer", () => {
    const answers = withBatchAnswer(
      NO_DERIVED,
      {
        results: [
          { kind: "thermal_conductivity", status: 200 },
          { kind: "power_factor", status: 422 },
        ] as unknown as Schema<"CalcBatchResponse">["results"],
      },
      sent,
      5,
    );

    for (const kind of ["thermal_conductivity", "power_factor"] as const) {
      expect(answers[kind].error?.code).toBe(UNEXPECTED_RESPONSE);
      expect(answers[kind].settled).toBe(asked.kinds[kind].body);
    }
  });
});

describe("what a batch sends", () => {
  const NOTHING_SENT = { body: null, kinds: null };
  const ask = (kinds: Schema<"CalcBatchRequest">["kinds"], m_eff = 1) =>
    derivedAsked({ ...BATCH, parameters: { m_eff }, kinds });
  const lastOf = (body: string | null) => ({
    body,
    kinds:
      body === null
        ? null
        : new Map(
            (JSON.parse(body) as Schema<"CalcBatchRequest">).kinds.map(
              (kind) => [
                kind as "power_factor",
                derivedAsked(JSON.parse(body) as Schema<"CalcBatchRequest">)
                  .kinds[kind as "power_factor"],
              ],
            ),
          ),
  });
  const kindsOf = (body: string | null) =>
    body === null
      ? null
      : (JSON.parse(body) as Schema<"CalcBatchRequest">).kinds;

  test("asks for every kind of new values", () => {
    expect(kindsOf(batchToSend(asked, NO_DERIVED, NOTHING_SENT))).toEqual(
      BATCH.kinds,
    );
    expect(
      batchToSend(derivedAsked(null), NO_DERIVED, lastOf(sent)),
    ).toBeNull();
  });

  test("a tab added asks only for its kind", () => {
    const answers = withBatchAnswer(NO_DERIVED, both(1, 2), sent, 5);
    const added = ask([
      "thermal_conductivity",
      "power_factor",
      "lorenz_number",
    ]);

    expect(kindsOf(batchToSend(added, answers, lastOf(sent)))).toEqual([
      "lorenz_number",
    ]);
  });

  test("a tab removed sends nothing when the rest are answered", () => {
    const answers = withBatchAnswer(NO_DERIVED, both(1, 2), sent, 5);

    expect(
      batchToSend(ask(["power_factor"]), answers, lastOf(sent)),
    ).toBeNull();
  });

  test("a tab removed during a batch keeps that batch, which answers the rest", () => {
    // Nothing answered yet: the batch for both kinds is on its way.
    expect(batchToSend(ask(["power_factor"]), NO_DERIVED, lastOf(sent))).toBe(
      sent,
    );
  });

  test("a tab added during a batch asks for every kind not yet answered, once", () => {
    const added = ask([
      "thermal_conductivity",
      "power_factor",
      "lorenz_number",
    ]);
    const body = batchToSend(added, NO_DERIVED, lastOf(sent));

    // The batch on its way may not have been sent yet, so the new one holds its kinds too.
    expect(kindsOf(body)).toEqual(added.batch?.kinds);
    expect(batchToSend(added, NO_DERIVED, lastOf(body))).toBe(body);

    // The answer of the batch on its way leaves the new one as it is, and its own ends it.
    const first = withBatchAnswer(NO_DERIVED, both(1, 2), sent, 5);
    expect(batchToSend(added, first, lastOf(body))).toBe(body);
    const second = withBatchAnswer(
      first,
      { results: [{ kind: "lorenz_number", status: 200, result: curve(3) }] },
      body ?? "",
      6,
    );
    expect(batchToSend(added, second, lastOf(body))).toBeNull();
  });

  test("an answer for values since changed answers none of the new ones", () => {
    const moved = ask(["thermal_conductivity", "power_factor"], 2);
    const body = batchToSend(moved, NO_DERIVED, lastOf(sent));
    expect(kindsOf(body)).toEqual(BATCH.kinds);

    const answers = withBatchAnswer(NO_DERIVED, both(1, 2), sent, null);

    // Its curve can show, as stale, but it settles only the old values.
    expect(answers.power_factor.settled).not.toBe(
      moved.kinds.power_factor.body,
    );
    // The batch for the new values is still the one to send, and not asked for again.
    expect(batchToSend(moved, answers, lastOf(body))).toBe(body);
  });

  test("a failure that retries by itself does not ask again", () => {
    const error = new ApiError(429, "client_calc_limit", "m", [], 1);
    const answers = withBatchFailure(NO_DERIVED, error, null, sent);

    expect(batchToSend(asked, answers, lastOf(sent))).toBe(sent);
  });
});

describe("curves with the RMSE of an answer at rest", () => {
  const answer = (
    rmse: number,
    issues: Schema<"CalcResponse">["issues"],
  ): Schema<"CalcResponse"> =>
    ({
      temperature_k: [300],
      curves: { seebeck_v_per_k: [rmse] },
      rmse: { seebeck: { value: rmse } },
      issues,
      measured_points: { electrical_conductivity_s_per_m: [1] },
    }) as unknown as Schema<"CalcResponse">;
  const calc = (
    result: Schema<"CalcResponse"> | null,
    busy = false,
  ): LiveCalc => ({ result, busy, stale: false, error: null });
  const curveIssue = { scope: "curve", quantity: "seebeck_v_per_k" };
  const rmseIssue = { scope: "rmse", quantity: "seebeck" };

  test("takes the curves of one and the RMSE, points and RMSE issues of the other", () => {
    const curves = answer(1, [curveIssue] as Schema<"CalcResponse">["issues"]);
    const rested = answer(2, [rmseIssue] as Schema<"CalcResponse">["issues"]);

    const merged = withRmseOf(calc(curves), calc(rested), false);

    expect(merged.result?.curves).toBe(curves.curves);
    expect(merged.result?.rmse).toBe(rested.rmse);
    expect(merged.result?.measured_points).toBe(rested.measured_points);
    expect(merged.result?.issues).toEqual([curveIssue, rmseIssue]);
    expect(merged.stale).toBe(false);
  });

  test("says the RMSE is not current while its answer is on the way", () => {
    const merged = withRmseOf(
      calc(answer(1, [])),
      calc(answer(2, []), true),
      false,
    );

    expect(merged.stale).toBe(true);
    expect(merged.busy).toBe(false);
  });

  test("says so at once when the values have not rested", () => {
    expect(
      withRmseOf(calc(answer(1, [])), calc(answer(2, [])), true).stale,
    ).toBe(true);
  });

  test("is behind with the points made from the data, unless their request failed", () => {
    const curves = calc(answer(1, []));
    const rmse = { ...calc(answer(2, [])), behind: true };
    const failed = new ApiError(422, "calculation_failed", "no result");

    expect(withRmseOf(curves, rmse, false).behind).toBe(true);
    expect(withRmseOf(curves, { ...rmse, error: failed }, false).behind).toBe(
      false,
    );
  });

  test("has no result without curves", () => {
    expect(
      withRmseOf(calc(null), calc(answer(2, [])), false).result,
    ).toBeNull();
  });
});
