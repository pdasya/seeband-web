import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import {
  growthShade,
  growthText,
  TemperatureInformation,
} from "@/model/TemperatureInformation";
import type { FitState } from "@/session/store";

afterEach(cleanup);

const done = (byTemperature: unknown[]): FitState =>
  ({
    status: "done",
    result: {
      parameters: {},
      parameter_errors: {},
      parameter_status: {},
      at_bounds: [],
      known_issues: [],
      held: [],
      status: "converged",
      diagnostics: { identifiability: { by_temperature: byTemperature } },
    },
  }) as unknown as FitState;

test("growth reads as × to two figures, ∞ where the rest cannot set it", () => {
  expect(growthText(1.0412)).toBe("×1,0");
  expect(growthText(6.611)).toBe("×6,6");
  expect(growthText(53.08)).toBe("×53");
  expect(growthText(null)).toBe("∞");
  expect(growthShade(1.1)).toBe(0);
  expect(growthShade(100)).toBe(1);
  expect(growthShade(null)).toBe(1);
});

test("a converged fit shows each parameter against each range, with the shares", () => {
  render(
    <TemperatureInformation
      fit={done([
        {
          lower_k: 2,
          upper_k: 50,
          points: 102,
          information_share: 0.45,
          error_growth: { fermi_energy: 2.7, "b2.mass_ratio": 1.8 },
        },
        {
          lower_k: 50,
          upper_k: 600,
          points: 28,
          information_share: 0.55,
          error_growth: { fermi_energy: 6.6, "b2.mass_ratio": null },
        },
      ])}
    />,
  );
  const table = screen.getByRole("table");
  expect(table.textContent).toContain("2–50 K");
  expect(table.textContent).toContain("102 pts");
  expect(table.textContent).toContain("×2,7");
  expect(table.textContent).toContain("∞");
  expect(table.textContent).toContain("55 %");
});

test("nothing without an assessment by temperature", () => {
  const { container } = render(<TemperatureInformation fit={done([])} />);
  expect(container.textContent).toBe("");
});
