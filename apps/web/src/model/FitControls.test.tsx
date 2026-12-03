import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import { NumericalDiagnostics } from "@/model/FitControls";
import { ENGINE } from "@/model/engineE7.fixture";
import type { FitState } from "@/session/store";

afterEach(cleanup);

test("diagnostics keep numerical consistency, zero-signal residuals and unknown quality distinct", () => {
  const fit: FitState = {
    status: "done",
    result: {
      parameters: {},
      parameter_errors: {},
      parameter_status: {},
      at_bounds: [],
      known_issues: [],
      held: [],
      status: "stalled",
      algorithm: "verified-sequential-v2",
      diagnostics: {
        termination: "cycle",
        stage_consistent: false,
        evaluations: 12,
        recoveries: 1,
        objectives: { seebeck: 1 },
        optimality: { seebeck: 0.1 },
        residuals: { seebeck: { rmse: 0.5, relative_l2: null, unit: "V/K" } },
        unidentified: ["m_eff"],
        uncertainty: "not_assessed",
        residual_adequacy: "not_assessed",
      },
    },
  };
  render(<NumericalDiagnostics fit={fit} />);
  expect(
    screen.getByText("Stages are not consistent at the returned parameters"),
  ).toBeTruthy();
  expect(
    screen.getByText(
      /RMSE 0,5 V\/K; relative L2 not defined for a zero signal/,
    ),
  ).toBeTruthy();
  expect(screen.getByText(/Fit-input residuals/)).toBeTruthy();
  expect(screen.getByText(/Not identified:/)).toBeTruthy();
  expect(
    screen.getByText(
      "Physical adequacy and parameter uncertainty have not been assessed.",
    ),
  ).toBeTruthy();
});

test("diagnostics name the bounds that limit a converged fit (#325)", () => {
  const fit: FitState = {
    status: "done",
    result: {
      parameters: {},
      parameter_errors: {},
      parameter_status: {},
      at_bounds: ["B", "D"],
      known_issues: [],
      held: [],
      status: "converged",
      algorithm: "verified-sequential-v2",
      diagnostics: {
        termination: "conditional_stage_optima",
        stage_consistent: true,
        evaluations: 40,
        recoveries: 0,
        objectives: {},
        optimality: {},
        residuals: {},
        unidentified: [],
        bound_limited: ["B", "D"],
      },
    },
  };
  render(<NumericalDiagnostics fit={fit} />);
  expect(screen.getByText("Limited by the bounds of B, D")).toBeTruthy();
});

test("an engine fit names its best start and outside starts, and offers no stability check", () => {
  const fit: FitState = {
    status: "done",
    result: {
      parameters: {},
      parameter_errors: {},
      parameter_status: {},
      at_bounds: [],
      known_issues: [],
      held: [],
      status: "converged",
      algorithm: "fit-engine-v1",
      diagnostics: {
        termination: "converged from lhs[2]",
        stage_consistent: true,
        evaluations: 32,
        recoveries: 4,
        objectives: { seebeck: 1 },
        optimality: { seebeck: 0.1 },
        residuals: {},
        unidentified: [],
        uncertainty: "not_assessed",
        residual_adequacy: "not_assessed",
        identifiability: {
          singular_values: [2, 1],
          rank_deficient: false,
          noise_model: "stated_errors_scaled_by_residuals",
          noise: { seebeck: 1 },
          errors_assessed: true,
          assessed: ["fermi_energy"],
          correlations: [[1]],
          by_parameter: {},
        },
        engine: { ...ENGINE, starts_requested: 9, starts_outside_domain: 4 },
      },
    } as unknown as FitState extends { result: infer R } ? R : never,
  };
  render(<NumericalDiagnostics fit={fit} />);
  expect(
    screen.getByText("Termination: Converged, best solution from start 3 of 8"),
  ).toBeTruthy();
  expect(
    screen.getByText(
      "32 evaluations; 4 starts outside the model's domain, not refined",
    ),
  ).toBeTruthy();
  expect(screen.getByText(/scaled up by the residuals/)).toBeTruthy();
  expect(screen.queryByText(/Check profiles/)).toBeNull();
});
