import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import { IterationLog } from "@/model/IterationLog";
import { IterationTrend } from "@/model/IterationTrend";
import type { FitModeDescription } from "@/model/selection";
import type { IterationPoint } from "@/session/store";

afterEach(cleanup);

const point = (
  iteration: number,
  chi2: number,
  stage: IterationPoint["stage"],
  fermiEnergy: number,
): IterationPoint => ({
  iteration,
  chi2,
  stage,
  start: "start",
  elapsedS: iteration / 10,
  parameters: { fermi_energy: fermiEnergy },
});

const QUICK = [point(1, 9, "quick", 100), point(2, 0.067, "quick", 200)];

test("the header shows no χ² of the quick pass, which is on a few points only", () => {
  render(<IterationTrend trace={QUICK} />);
  expect(screen.getByTestId("iteration-trend").textContent).toContain(
    "Quick pass",
  );
  expect(screen.getByRole("img").getAttribute("aria-label")).toContain(
    "quick pass",
  );
});

test("on all points the header shows χ², and without the line names the stage for a reader", () => {
  render(
    <IterationTrend
      trace={[...QUICK, point(5, 1.58, "all", 210)]}
      line={false}
    />,
  );
  expect(screen.getByTestId("iteration-trend").textContent).toContain(
    "χ² 1,58",
  );
  expect(screen.queryByRole("img")).toBeNull();
  expect(screen.getByText(/on all points · Iteration 5/)).toBeTruthy();
});

test("the log gives each move in its display unit", () => {
  const mode = {
    parameters: [
      {
        name: "fermi_energy",
        display_scale: 1,
        fit_scale: 1,
        display_factor: 1 / 11604.518,
        display_unit: "eV",
      },
    ],
  } as unknown as FitModeDescription;
  render(<IterationLog trace={QUICK} mode={mode} />);
  // Folded, it draws no rows: a fit can send thousands.
  expect(screen.queryByText(/ eV$/)).toBeNull();
  const log = screen.getByTestId("iteration-log") as HTMLDetailsElement;
  log.open = true;
  fireEvent(log, new Event("toggle"));
  expect(screen.getByRole("region").getAttribute("tabindex")).toBe("0");
  expect(screen.getByText(/ eV$/)).toBeTruthy();
});
