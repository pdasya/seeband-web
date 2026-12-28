import assert from "node:assert/strict";

import contract from "@seeband/api-client/openapi.json";
// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { useSessionStore } from "@entities/session";
import type { Schema } from "@shared/api";

import { ParametersPanel } from "./parameters-panel";

vi.stubGlobal(
  "ResizeObserver",
  class {
    observe() {}
    unobserve() {}
    disconnect() {}
  },
);
const MODELS = Object.values(
  contract.paths["/api/models"].get.responses["200"].content["application/json"]
    .examples,
)[0]?.value;
assert(MODELS);
const original = useSessionStore.getState();
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  useSessionStore.setState(original, true);
});

test("ionized S-only structural B stays editable, with a closed lock set by the mode", () => {
  const source = (MODELS.models as Schema<"ModelResponse">[]).find(
    (model) => model.id === "dpb",
  );
  assert(source);
  const mode = source.fit_modes.find((mode) => mode.id === "dpb_s");
  assert(mode);
  const rho = source.fit_modes.find((mode) => mode.id === "dpb_s_rho");
  assert(rho);
  const b = rho.parameters.find((p) => p.name === "B");
  assert(b);
  const structural = {
    ...b,
    role: "fixed" as const,
    scattering: ["ionized"],
    bounds_editable: false,
    fit_bounds: null,
    display_range: { minimum: 0, maximum: 10000, step: 0.01, default: 1 },
  };
  const query = new QueryClient({
    defaultOptions: { queries: { staleTime: Infinity } },
  });
  // The panel reads the description of the session's parameterization.
  query.setQueryData(["models", "explicit_density_v1"], {
    ...MODELS,
    models: [
      {
        ...source,
        fit_modes: [
          { ...mode, parameter_overrides: { ionized: [structural] } },
        ],
      },
    ],
  });
  useSessionStore.setState({
    selection: {
      ...original.selection,
      model: "dpb",
      fitMode: "dpb_s",
      scattering: "ionized",
      parameterization: "explicit_density_v1",
    },
    parameters: { dpb_s: { B: 1 } },
    customBounds: { dpb_s: { B: { lower: 0.9, upper: 1.1 } } },
  });
  render(
    <QueryClientProvider client={query}>
      <ParametersPanel />
    </QueryClientProvider>,
  );
  const field = screen.getByRole("textbox", { name: "B" }) as HTMLInputElement;
  expect(field.disabled).toBe(false);
  expect(screen.queryByRole("button", { name: /Hold B/ })).toBeNull();
  // Closed, focusable, and not a toggle: the mode sets it, the user cannot let a fit move it.
  const lock = screen.getByRole("button", {
    name: "B: set manually in this mode",
  });
  expect(lock.getAttribute("aria-disabled")).toBe("true");
  expect(lock.getAttribute("aria-pressed")).toBeNull();
  lock.focus();
  expect(document.activeElement).toBe(lock);
  fireEvent.change(field, { target: { value: "9" } });
  fireEvent.blur(field);
  expect(useSessionStore.getState().parameters.dpb_s?.B).toBe(9);

  // A held row's lock keeps its pressed state, which its style reads, under its tooltip.
  const [hold] = screen.getAllByRole("button", { name: /^Hold / });
  assert(hold);
  expect(hold.getAttribute("data-state")).toBe("off");
  fireEvent.click(hold);
  expect(hold.getAttribute("aria-pressed")).toBe("true");
  expect(hold.getAttribute("data-state")).toBe("on");
});

// A fit searches the fit bounds, which can be far wider than the desktop's slider, such as
// B in 0.1 to 10 against 0.9 to 1.1, so a fitted B of 10 sat past its slider's end.
const bPanel = (
  customBounds: Record<string, { lower: number; upper: number }>,
) => {
  const query = new QueryClient({
    defaultOptions: { queries: { staleTime: Infinity, retry: false } },
  });
  query.setQueryData(["models", "explicit_fermi_v1"], MODELS);
  useSessionStore.setState({
    selection: {
      ...original.selection,
      model: "dpb",
      fitMode: "dpb_s_rho",
      scattering: "acPh",
      parameterization: "explicit_fermi_v1",
      bandConfiguration: "cb_cb",
    },
    parameters: { dpb_s_rho: { B: 1 } },
    customBounds: { dpb_s_rho: customBounds },
  });
  render(
    <QueryClientProvider client={query}>
      <ParametersPanel />
    </QueryClientProvider>,
  );

  return screen.getByRole("textbox", { name: "B" }) as HTMLInputElement;
};

test("a fitted parameter's control spans the fit bounds of the description", () => {
  const field = bPanel({});
  const slider = screen.getByRole("slider", { name: "B" });
  expect(slider.getAttribute("aria-valuemin")).toBe("0.1");
  expect(slider.getAttribute("aria-valuemax")).toBe("10");
  fireEvent.change(field, { target: { value: "10" } });
  fireEvent.blur(field);
  expect(useSessionStore.getState().parameters.dpb_s_rho?.B).toBe(10);
});

test("a fitted parameter's control spans the user's own bounds", () => {
  const field = bPanel({ B: { lower: 0.5, upper: 2 } });
  const slider = screen.getByRole("slider", { name: "B" });
  expect(slider.getAttribute("aria-valuemin")).toBe("0.5");
  expect(slider.getAttribute("aria-valuemax")).toBe("2");
  fireEvent.change(field, { target: { value: "10" } });
  fireEvent.blur(field);
  expect(useSessionStore.getState().parameters.dpb_s_rho?.B).toBe(1);
});

test("a field only left keeps every digit, and a number typed as it shows counts as typed", () => {
  const field = bPanel({});
  const stored = () => useSessionStore.getState().parameters.dpb_s_rho?.B;
  act(() => {
    useSessionStore.setState({ parameters: { dpb_s_rho: { B: 2.7761234 } } });
  });
  expect(field.value).toBe("2,77612");
  fireEvent.focus(field);
  fireEvent.blur(field);
  expect(stored()).toBe(2.7761234);
  fireEvent.change(field, { target: { value: "2,7761" } });
  fireEvent.change(field, { target: { value: "2,77612" } });
  fireEvent.blur(field);
  expect(stored()).toBe(2.77612);
});
