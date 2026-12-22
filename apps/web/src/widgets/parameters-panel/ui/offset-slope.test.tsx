// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { useSessionStore } from "@entities/session";
import { TooltipProvider } from "@shared/ui/tooltip";

import { OffsetSlopeField, OffsetSlopeRow } from "./offset-slope";

const original = useSessionStore.getState();

beforeEach(() => {
  useSessionStore.setState({
    selection: {
      ...original.selection,
      model: "dpb",
      parameterization: "explicit_potential_v1",
      bandConfiguration: "vb_vb",
    },
  });
});
afterEach(() => {
  cleanup();
  useSessionStore.setState(original, true);
});

const stored = () => useSessionStore.getState().selection.bandOffsetSlopeEvPerK;

test("a typed slope is stored in eV/K, and only then has a row on the panel", () => {
  const onValidity = vi.fn();
  render(
    <TooltipProvider>
      <OffsetSlopeField onValidity={onValidity} />
      <OffsetSlopeRow />
    </TooltipProvider>,
  );
  expect(screen.queryByText(/× 10⁻⁴ eV\/K/)).toBeNull();
  const field = screen.getByRole("textbox", { name: /dΔ\/dT/ });

  fireEvent.change(field, { target: { value: "2.2" } });
  expect(stored()).toBeUndefined();
  fireEvent.blur(field);
  expect(stored()).toBeCloseTo(2.2e-4, 18);
  expect(screen.getByText("2,2 × 10⁻⁴ eV/K")).toBeTruthy();
  expect(onValidity).toHaveBeenLastCalledWith(false);
});

test("a slope the server refuses is marked, and the stored one stays", () => {
  const onValidity = vi.fn();
  useSessionStore.getState().setSelection({ bandOffsetSlopeEvPerK: 1e-4 });
  render(
    <TooltipProvider>
      <OffsetSlopeField onValidity={onValidity} />
    </TooltipProvider>,
  );
  const field = screen.getByRole("textbox", { name: /dΔ\/dT/ });

  fireEvent.change(field, { target: { value: "200" } });
  fireEvent.keyDown(field, { key: "Enter" });
  expect(screen.getByRole("alert")).toBeTruthy();
  expect(field.getAttribute("aria-invalid")).toBe("true");
  expect(onValidity).toHaveBeenLastCalledWith(true);
  expect(stored()).toBe(1e-4);
});

test("another model drops the slope", () => {
  const { setSelection, chooseModel } = useSessionStore.getState();
  const settings = {
    fitMode: "spb_s",
    scattering: "acPh",
    band1Degeneracy: 1,
    band2Degeneracy: 1,
  };
  setSelection({ bandOffsetSlopeEvPerK: 1e-4 });
  chooseModel("spb", settings, undefined);
  chooseModel("dpb", { ...settings, fitMode: "dpb_s" }, undefined);
  expect(stored()).toBeUndefined();
});
