// @vitest-environment jsdom
import { afterEach, expect, test } from "vitest";
import { cleanup, render } from "@testing-library/react";
import { IdentifiabilityDetails } from "./IdentifiabilityDetails";

afterEach(cleanup);

test("lists each parameter's finding and the pairs correlated above 0.99", () => {
  const { container } = render(
    <IdentifiabilityDetails
      found={{
        parameters: ["B", "band_gap", "m_eff"],
        singular_values: [10, 1, 0.25],
        rank_deficient: false,
        noise_model: "residual_rms_per_quantity",
        noise: { seebeck: 1e-6 },
        errors_assessed: true,
        assessed: ["B", "band_gap", "m_eff"],
        correlations: [
          [1, 0.5, 0.997],
          [0.5, 1, 0.3],
          [0.997, 0.3, 1],
        ],
        by_parameter: {
          B: {
            identification: "weakly_identified",
            reasons: ["correlation_above_0_99"],
            standard_error: 0.02,
            relative_error: 0.025,
          },
          band_gap: {
            identification: "identified",
            reasons: [],
            standard_error: 3,
            relative_error: 0.0038,
          },
          m_eff: {
            identification: "weakly_identified",
            reasons: ["correlation_above_0_99"],
            standard_error: 0.016,
            relative_error: 0.013,
          },
        },
      }}
    />,
  );
  const text = container.textContent ?? "";
  expect(text).toContain("Smallest to largest singular value: 0.025");
  expect(text).toContain(
    "relative standard error 2.5 %; weakly determined, |correlation| above 0.99",
  );
  expect(text).toContain("no sign of weak determination");
  expect(text).toMatch(/Correlation of .+ and .+: 0\.997/);
  expect(text).not.toContain("Rank deficient");
});

test("an exact fit says that standard errors are not assessed", () => {
  const { container } = render(
    <IdentifiabilityDetails
      found={{
        parameters: ["fermi_energy"],
        singular_values: [1],
        rank_deficient: true,
        noise_model: "residual_rms_per_quantity",
        noise: { seebeck: 0 },
        errors_assessed: false,
        assessed: [],
        correlations: [],
        by_parameter: {
          fermi_energy: {
            identification: "not_determined",
            reasons: ["rank_deficient"],
            standard_error: null,
            relative_error: null,
          },
        },
      }}
    />,
  );
  const text = container.textContent ?? "";
  expect(text).toContain("Rank deficient");
  expect(text).toContain("standard errors are not assessed");
  expect(text).toContain("not determined, no independent effect on the data");
});
