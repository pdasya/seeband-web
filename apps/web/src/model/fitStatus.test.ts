// @vitest-environment node
import { describe, expect, test } from "vitest";

import {
  boundLimitedText,
  fitBadge,
  fitBlockerText,
  fitFailureText,
  missingDataText,
} from "@/model/fitStatus";
import type { FitResult, FitState } from "@/session/store";
import { STRINGS } from "@/strings";

const done = (result: Partial<FitResult>): FitState => ({
  status: "done",
  result: {
    parameters: {},
    parameter_errors: {},
    parameter_status: {},
    at_bounds: [],
    known_issues: [],
    status: "converged",
    ...result,
  } as FitResult,
});

const running = (iteration: number | null): FitState => ({
  status: "running",
  iteration,
  lastParameters: null,
});

describe("fitBadge", () => {
  test.each<[FitState, boolean, object | null]>([
    [{ status: "idle" }, true, null],
    [
      { status: "waiting" },
      true,
      { status: "running", detail: "waiting in the queue" },
    ],
    [running(null), true, { status: "running" }],
    [running(3), true, { status: "running", detail: "iteration 3" }],
    [
      { status: "stopped", iteration: 3, lastParameters: null },
      true,
      { status: "stopped", detail: "at iteration 3" },
    ],
    [
      { status: "stopped", iteration: null, lastParameters: null },
      true,
      { status: "stopped" },
    ],
    [
      done({ iterations: 5 }),
      true,
      { status: "converged", detail: "in 5 iter." },
    ],
    [done({ iterations: null }), true, { status: "converged" }],
    [done({ status: "iteration_limit" }), true, { status: "iterationLimit" }],
    [done({ status: "failed" }), true, { status: "failed" }],
    [
      {
        status: "failed",
        failure: { code: "x", message: "m", details: [] },
      },
      true,
      { status: "failed" },
    ],
  ])("%j", (fit, iterative, badge) => {
    expect(fitBadge(fit, iterative)).toEqual(badge);
  });

  test("a single-pass mode shows no counter, whatever it receives", () => {
    expect(fitBadge(running(3), false)).toEqual({ status: "running" });
    expect(
      fitBadge(
        { status: "stopped", iteration: 3, lastParameters: null },
        false,
      ),
    ).toEqual({ status: "stopped" });
    expect(fitBadge(done({ iterations: 1 }), false)).toEqual({
      status: "finished",
    });
  });
});

describe("fitFailureText", () => {
  const failed = (code: string): FitState => ({
    status: "failed",
    failure: { code, message: "SECRET-VALUE", details: [] },
  });

  test("has none for a fit that did not fail", () => {
    expect(fitFailureText({ status: "idle" })).toBeNull();
    expect(fitFailureText(done({}))).toBeNull();
    expect(fitFailureText(done({ status: "iteration_limit" }))).toBeNull();
  });

  test.each([
    [
      "The fit encountered band parameters with no finite chemical potential.",
      "no finite chemical potential",
    ],
    [
      "The chemical-potential balance could not be verified during the fit.",
      "could not verify the chemical-potential balance",
    ],
    [
      "The fit started from a zero band mass, which has no finite chemical potential.",
      "Start from a nonzero mass",
    ],
    [
      "The fit started from a Fermi energy outside the band selected by the mass sign, which has no finite chemical potential.",
      "Start from E_F above 0 for m > 0, or below 0 for m < 0",
    ],
    [
      "The fit started from a Fermi energy at or above the higher edge of two valence bands, which has no finite chemical potential.",
      "Start from E_F below the higher band edge, max(0, E_g)",
    ],
  ])("explains the fit failure %s", (message, explanation) => {
    expect(fitFailureText(done({ status: "failed", message }))).toContain(
      explanation,
    );
  });

  test("is in our words, with a text for an unknown code", () => {
    expect(fitFailureText(failed("fit_timeout"))).toContain("time limit");
    expect(fitFailureText(failed("stream_ended"))).toContain("connection");
    expect(fitFailureText(failed("fit_queue_full"))).toContain("Too many");
    expect(fitFailureText(failed("client_fit_limit"))).toContain(
      "too many fits running",
    );
    expect(fitFailureText(failed("invalid_fit"))).toContain("refused");
    expect(fitFailureText(failed("anything"))).toBe(
      "The fit failed on the server. Try again.",
    );
    expect(fitFailureText(failed("anything"))).not.toContain("SECRET");
  });

  test("a rejected Fermi energy gives the carrier-specific reason for a failed fit", () => {
    expect(
      fitFailureText({
        status: "failed",
        failure: {
          code: "validation_error",
          message: "Invalid request",
          details: [
            {
              location: ["body"],
              code: "fermi_energy_carrier_mismatch",
              message: "details from server",
            },
          ],
        },
      }),
    ).toContain("Adjust E_F.");
  });

  test("a fit that ended with no result gives the API's fixed reason, and nothing else", () => {
    expect(
      fitFailureText(
        done({
          status: "failed",
          message: "The start values do not fit the bounds.",
        }),
      ),
    ).toBe("The start values do not fit the bounds.");
    expect(
      fitFailureText(done({ status: "failed", message: "SECRET-VALUE" })),
    ).toBe("The fit could not finish. Change the values, and try again.");
    expect(fitFailureText(done({ status: "failed" }))).toBe(
      "The fit could not finish. Change the values, and try again.",
    );
  });
});

describe("fitBlockerText, for bounds", () => {
  test("names each parameter as the user sees it", () => {
    expect(
      fitBlockerText({
        reason: "start_outside_bounds",
        parameters: ["band_gap", "B"],
      }),
    ).toBe("A fit cannot start outside its bounds: E_g, B.");
  });
});

describe("missingDataText", () => {
  test("names what is missing, and nothing for other blockers", () => {
    expect(
      missingDataText({ reason: "missing_data", quantities: ["resistivity"] }),
    ).toBe("Missing data: ρ");
    expect(missingDataText({ reason: "interpolating" })).toBeNull();
    expect(missingDataText(null)).toBeNull();
  });
});

describe("fitBlockerText", () => {
  test("names the quantities", () => {
    expect(
      fitBlockerText({
        reason: "missing_data",
        quantities: ["seebeck", "resistivity"],
      }),
    ).toBe("Missing data: S, ρ");
    expect(
      fitBlockerText({ reason: "no_points_in_range", quantities: ["hall"] }),
    ).toBe("No points in the fit range for R_H.");
  });
});

test("verified numerical settlement and stalling remain distinct", () => {
  expect(fitBadge(done({ algorithm: "verified-sequential-v2" }), true)).toEqual(
    { status: "settled" },
  );
  expect(
    fitBadge(
      done({ algorithm: "verified-sequential-v2", status: "stalled" }),
      true,
    ),
  ).toEqual({ status: "stalled" });
});

test("a joint fit with undetermined parameters never reads as settled (#282)", () => {
  expect(
    fitBadge(
      done({ algorithm: "joint-least-squares-v1", status: "not_determined" }),
      false,
    ),
  ).toEqual({ status: "notDetermined" });
});

test("a converged verified fit that its bounds limit is a warning, not a settled fit (#325)", () => {
  const diagnostics = {
    termination: "conditional_stage_optima",
    stage_consistent: true,
    evaluations: 40,
    recoveries: 0,
    objectives: {},
    optimality: {},
    residuals: {},
    unidentified: [],
    bound_limited: ["B", "D"],
  };
  expect(
    fitBadge(done({ algorithm: "verified-sequential-v2", diagnostics }), true),
  ).toEqual({ status: "settledAtBound" });
  expect(
    boundLimitedText(
      done({ algorithm: "verified-sequential-v2", diagnostics }),
    ),
  ).toMatch(/^The bounds of B, D hold this fit/);
  // Only a converged fit is limited: a stalled one says so already.
  expect(
    fitBadge(
      done({
        algorithm: "verified-sequential-v2",
        status: "stalled",
        diagnostics,
      }),
      true,
    ),
  ).toEqual({ status: "stalled" });
  expect(
    fitBadge(
      done({
        algorithm: "verified-sequential-v2",
        diagnostics: { ...diagnostics, bound_limited: [] },
      }),
      true,
    ),
  ).toEqual({ status: "settled" });
});

test("a legacy fit that met its stop rule names the rule, not convergence", () => {
  expect(fitBadge(done({ iterations: 3 }), true, 0.1)).toEqual({
    status: "converged",
    detail:
      "(each parameter changed by at most 10 % in the last iteration) in 3 iter.",
  });
  // A single-pass fit has no rule of its own: its solver returned.
  expect(fitBadge(done({ iterations: 1 }), false, 0.1)).toEqual({
    status: "finished",
  });
  expect(STRINGS.status.converged).toBe("Stopped by its rule");
});
