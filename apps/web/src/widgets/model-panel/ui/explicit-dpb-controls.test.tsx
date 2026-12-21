// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import { useSessionStore } from "@entities/session";

import { ExplicitDpbControls } from "./explicit-dpb-controls";

const original = useSessionStore.getState();
afterEach(() => {
  cleanup();
  useSessionStore.setState(original, true);
});

test("historical provenance is safe text even for a malformed imported string", () => {
  useSessionStore.setState({
    selection: {
      ...original.selection,
      model: "dpb",
      parameterization: "explicit_density_v1",
      bandConfiguration: "cb_cb",
      netElectronDensityPerM3: 2e24,
      legacySource: "{ malformed imported provenance",
    },
  });
  const { container } = render(<ExplicitDpbControls />);
  expect(container.querySelector("pre")?.textContent).toBe(
    "{ malformed imported provenance",
  );
});

test("archived fixed-density sessions keep their inputs without editable carrier controls", () => {
  useSessionStore.setState({
    selection: {
      ...original.selection,
      model: "dpb",
      parameterization: "explicit_density_v1",
      bandConfiguration: "vb_cb",
      netElectronDensityPerM3: -2e24,
    },
  });
  render(<ExplicitDpbControls />);
  expect(screen.queryByRole("radio")).toBeNull();
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.queryByText(/n − p =/)).toBeNull();
  expect(screen.getByText("Archived fixed-density session")).toBeTruthy();
  expect(useSessionStore.getState().selection.netElectronDensityPerM3).toBe(
    -2e24,
  );
});

test("a Fermi-energy session without a saved source shows nothing here", () => {
  useSessionStore.setState({
    selection: {
      ...original.selection,
      model: "dpb",
      parameterization: "explicit_fermi_v1",
      bandConfiguration: "vb_cb",
    },
  });
  const { container } = render(<ExplicitDpbControls />);
  expect(container.textContent).toBe("");
});
