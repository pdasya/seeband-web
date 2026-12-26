// @vitest-environment node
import { describe, expect, test } from "vitest";

import type { GuessOutcome } from "../model/store";
import { guessBadge, guessMessages } from "./guess-status";

const RANGE = { min_temperature_k: 25.5, max_temperature_k: 750 };
const APPLIED: GuessOutcome = {
  kind: "applied",
  netRange: RANGE,
  warnings: [],
};

describe("guessBadge", () => {
  test("gives the net's real range, while no fit has taken over", () => {
    expect(guessBadge(APPLIED, { status: "idle" })).toEqual({
      status: "suggested",
      detail: "· net 25,5–750 K",
    });
    expect(guessBadge(APPLIED, { status: "waiting" })).toBeNull();
    expect(guessBadge(null, { status: "idle" })).toBeNull();
    expect(
      guessBadge({ kind: "not_finite", warnings: [] }, { status: "idle" }),
    ).toBeNull();
  });

  test("a start from the neural net adds no badge: the button already says it", () => {
    expect(
      guessBadge({ ...APPLIED, neural: true }, { status: "idle" }),
    ).toBeNull();
    expect(
      guessBadge({ ...APPLIED, plain: true }, { status: "idle" }),
    ).toBeNull();
  });
});

describe("guessMessages", () => {
  test("an applied guess says nothing unless it has a warning", () => {
    expect(guessMessages(APPLIED)).toEqual([]);
    expect(
      guessMessages({ ...APPLIED, warnings: ["underdetermined_fit"] })[0],
    ).toContain("too few temperatures");
    // This one has its own outcome, so no text repeats it.
    expect(
      guessMessages({ ...APPLIED, warnings: ["m_eff_rounds_to_zero"] }),
    ).toEqual([]);
  });

  test.each<GuessOutcome>([
    APPLIED,
    {
      kind: "no_net",
      firstK: 100.25,
      lastK: 200,
      available: [RANGE],
      warnings: [],
    },
  ])("row-order wording also works without an estimate ($kind)", (outcome) => {
    expect(
      guessMessages({ ...outcome, warnings: ["unsorted_temperature"] }),
    ).toContain("The rows were not in order of T, so they were sorted first.");
  });

  test("no net names its span and every range, with a comma", () => {
    expect(
      guessMessages({
        kind: "no_net",
        firstK: 100.25,
        lastK: 200,
        available: [RANGE, { min_temperature_k: 300, max_temperature_k: 800 }],
        warnings: [],
      })[0],
    ).toBe(
      "No neural net covers 100,3–200 K, so the values stay as they are. The nets cover 25,5–750 K, 300–800 K.",
    );
  });

  test("unchanged starts retain warnings without an applied badge or success message", () => {
    const outcome: GuessOutcome = {
      kind: "unchanged",
      warnings: ["underdetermined_fit"],
    };
    expect(guessBadge(outcome, { status: "idle" })).toBeNull();
    expect(guessMessages(outcome)).toHaveLength(1);
    expect(guessMessages(outcome)[0]).toContain("too few temperatures");
  });

  test("a limit has its own text", () => {
    expect(
      guessMessages({ kind: "failed", code: "rate_limited", warnings: [] })[0],
    ).toContain("Try again");
    expect(
      guessMessages({ kind: "failed", code: "other", warnings: [] })[0],
    ).toContain("could not be calculated");
  });
});
