import assert from "node:assert/strict";
// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import contract from "../../../../packages/api-client/openapi.json";
import { apiClient } from "@/api/client";
import { multibandSeebeckOnly, ParametersPanel } from "@/model/ParametersPanel";
import type { ModelDescription } from "@/model/selection";
import { useSessionStore } from "@/session/store";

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
  useSessionStore.setState(original, true);
});

test("ionized S-only structural B stays editable, with a closed lock set by the mode", () => {
  const source = (MODELS.models as ModelDescription[]).find(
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

// E_F is drawn with a subscript, so the note is matched by its whole text.
const note = (pattern: RegExp) => (_: string, element: Element | null) =>
  element?.tagName === "P" && pattern.test(element.textContent ?? "");

function explicitPanel(
  bandConfiguration: "vb_vb" | "vb_cb" | "cb_cb",
  liveIssues: readonly string[] = [],
) {
  assert(MODELS);
  const source = (MODELS.models as ModelDescription[]).find(
    (model) => model.id === "dpb",
  );
  assert(source);
  const mode = source.fit_modes.find((mode) => mode.id === "dpb_s");
  assert(mode);
  const energy = mode.parameters.find((p) => p.name === "fermi_energy");
  const gap = mode.parameters.find((p) => p.name === "band_gap");
  const mass = mode.parameters.find((p) => p.name === "m_eff");
  assert(energy && gap && mass);
  const query = new QueryClient({
    defaultOptions: { queries: { staleTime: Infinity, retry: false } },
  });
  query.setQueryData(["models", "explicit_fermi_v1"], {
    ...MODELS,
    models: [
      {
        ...source,
        fit_modes: [
          {
            ...mode,
            band_2_edge: "band_offset_k",
            parameters: [
              { ...mass, name: "mass_ratio" },
              { ...gap, name: "band_offset_k" },
              energy,
            ],
          },
        ],
      },
    ],
  });
  useSessionStore.setState({
    selection: {
      ...original.selection,
      model: "dpb",
      fitMode: "dpb_s",
      scattering: mode.default_scattering ?? null,
      parameterization: "explicit_fermi_v1",
      bandConfiguration,
    },
    parameters: {
      dpb_s: { mass_ratio: 1, band_offset_k: 1000, fermi_energy: 500 },
    },
  });
  render(
    <QueryClientProvider client={query}>
      <ParametersPanel liveIssues={liveIssues} />
    </QueryClientProvider>,
  );
}

test("S alone with two bands cautions above the fields, and says when E_F is in the gap", () => {
  const domain = vi.spyOn(apiClient, "getDpbParameterDomain");
  explicitPanel("vb_cb");
  const caution = screen.getByText(
    /^Seebeck data alone can leave several band parameters undetermined\./,
  );
  // Above the first field.
  expect(
    caution.compareDocumentPosition(
      screen.getByRole("textbox", { name: "EF" }),
    ) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(screen.queryByText(note(/every EF inside the gap/))).toBeNull();
  cleanup();
  explicitPanel("vb_cb", ["fermi_energy_in_gap"]);
  expect(
    screen.getByText(
      note(
        /^With these band edges, every EF inside the gap gives the same curves\.$/,
      ),
    ),
  ).toBeTruthy();
  domain.mockRestore();
});

test("the caution is for S alone with more than one band", () => {
  expect(
    multibandSeebeckOnly({ quantities: ["seebeck"], band_2_edge: "band_gap" }),
  ).toBe(true);
  expect(
    multibandSeebeckOnly({
      quantities: ["seebeck", "resistivity"],
      band_2_edge: "band_gap",
    }),
  ).toBe(false);
  expect(
    multibandSeebeckOnly({ quantities: ["seebeck"], band_2_edge: null }),
  ).toBe(false);
});

test("two valence bands show the admissible E_F from the server", async () => {
  const domain = vi
    .spyOn(apiClient, "getDpbParameterDomain")
    .mockResolvedValue({ upper: 1000, inclusive: false, empty: false });
  explicitPanel("vb_vb");
  expect(
    await screen.findByText(note(/^Transport needs EF below .+ eV\./)),
  ).toBeTruthy();
  expect(domain).toHaveBeenCalledWith(
    {
      name: "fermi_energy",
      band_configuration: "vb_vb",
      fermi_energy: 0,
      band_offset_k: 1000,
      mass_ratio: 1,
      band_1_degeneracy: 1,
      band_2_degeneracy: 1,
    },
    expect.anything(),
  );
  domain.mockRestore();
});

test("two conduction bands show the lower E_F limit", async () => {
  const domain = vi
    .spyOn(apiClient, "getDpbParameterDomain")
    .mockResolvedValue({ lower: 0, inclusive: false, empty: false });
  explicitPanel("cb_cb");
  expect(
    await screen.findByText(note(/^Transport needs EF above 0 eV\./)),
  ).toBeTruthy();
  domain.mockRestore();
});

test("a valence and a conduction band ask for no E_F limit", () => {
  const domain = vi.spyOn(apiClient, "getDpbParameterDomain");
  explicitPanel("vb_cb");
  expect(screen.queryByText(note(/Transport needs/))).toBeNull();
  expect(domain).not.toHaveBeenCalled();
  domain.mockRestore();
});

// A fit searches the fit bounds, which can be far wider than the desktop's slider, such as
// B in 0.1 to 10 against 0.9 to 1.1, so a fitted B of 10 sat past its slider's end.
function bPanel(
  customBounds: Record<string, { lower: number; upper: number }>,
) {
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
}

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
