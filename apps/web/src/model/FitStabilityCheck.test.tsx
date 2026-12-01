// @vitest-environment jsdom
import { afterEach, expect, test, vi } from "vitest";
import { cleanup, fireEvent, render } from "@testing-library/react";
import type { components } from "@seeband/api-client";

import { StabilityFindings } from "./FitStabilityCheck";

afterEach(cleanup);

type FitStability = components["schemas"]["FitStability"];

const shown = (_name: string, value: number, signed = false) =>
  `${signed && value > 0 ? "+" : ""}${value}`;

const FOUND: FitStability = {
  centre_status: "converged",
  centre: { m_eff: 1.19, band_gap: 1500, fermi_energy: 300 },
  noise_model: "residual_rms_per_quantity",
  noise: { seebeck: 1e-6 },
  profile_threshold: 3.84,
  range_dependent_ratio: 3,
  complete: true,
  range_dependent: ["m_eff"],
  sub_ranges: [
    {
      name: "lower",
      min_temperature_k: 100,
      max_temperature_k: 550,
      points: { seebeck: 10 },
      status: "converged",
      skipped: null,
      by_parameter: {
        m_eff: {
          finding: "consistent",
          value: 1.2,
          change: 0.01,
          standard_error: 0.02,
          ratio: 0.5,
        },
      },
    },
    {
      name: "upper",
      min_temperature_k: 350,
      max_temperature_k: 800,
      points: { seebeck: 10 },
      status: "converged",
      skipped: null,
      by_parameter: {
        m_eff: {
          finding: "range_dependent",
          value: 1.4,
          change: 0.21,
          standard_error: 0.03,
          ratio: 7,
        },
      },
    },
  ],
  profiles: [
    {
      parameter: "fermi_energy",
      points: [
        { value: -57, delta_chi_square: -12.8 },
        { value: 300, delta_chi_square: 0 },
      ],
      lower: -163,
      upper: null,
      lower_end: "crossed",
      upper_end: "not_reached",
      lowest_delta_chi_square: -12.8,
      centre_excess: 0,
      better_start: { m_eff: 1.2, band_gap: 1500, fermi_energy: -57 },
    },
  ],
};

test("lists sub-range changes, range dependence and profile ranges", () => {
  const { container } = render(
    <StabilityFindings found={FOUND} shown={shown} onUseStart={() => {}} />,
  );
  const text = container.textContent ?? "";
  expect(text).toContain("Lower part, 100 to 550 K: converged");
  expect(text).toContain(
    "changed by +0.21; depends on the fit range, 7 standard errors",
  );
  expect(text).toContain("Depends on the fit range: m");
  expect(text).toContain("-163 to not reached in the steps taken");
  expect(text).toContain(
    "all the data fit better than at this result, by Δχ² = 12,8",
  );
});

test("offers the better point as the start", () => {
  const onUseStart = vi.fn();
  const { getByRole } = render(
    <StabilityFindings found={FOUND} shown={shown} onUseStart={onUseStart} />,
  );
  fireEvent.click(
    getByRole("button", { name: "Use these values as the start" }),
  );
  expect(onUseStart).toHaveBeenCalledWith({
    m_eff: 1.2,
    band_gap: 1500,
    fermi_energy: -57,
  });
});

test("says nothing else was assessed when the refit from the values did not converge", () => {
  const { container } = render(
    <StabilityFindings
      found={{
        ...FOUND,
        centre_status: "stalled",
        sub_ranges: [],
        profiles: [],
      }}
      shown={shown}
      onUseStart={() => {}}
    />,
  );
  expect(container.textContent).toContain(
    "ended as “stalled”, so nothing else was assessed",
  );
});
