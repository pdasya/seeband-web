// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import type { FitState } from "@entities/session";
import {
  done,
  ENGINE,
  mode,
  RESULT,
} from "@entities/session/lib/engine-e7.fixture";
import type { Schema } from "@shared/api";

import { OtherSolutions } from "./other-solutions";

afterEach(cleanup);

const withEngine = (engine: Partial<typeof ENGINE>): FitState => ({
  status: "done",
  result: {
    ...RESULT,
    diagnostics: { engine: { ...ENGINE, ...engine } },
  } as unknown as Schema<"FitResponse">,
});

test("shows each solution beside the best and marks the parameters that differ", () => {
  render(<OtherSolutions fit={done} mode={mode} scattering="acPh" />);
  const table = screen.getByRole("table", {
    name: "The best solution and the others",
  });
  expect(within(table).getAllByRole("columnheader")).toHaveLength(4);
  expect(table.textContent).toContain("exact twin · same curves");
  const varying = table.querySelectorAll("tr[data-varies]");
  expect(varying).toHaveLength(3);
  expect(screen.getAllByRole("note")[0]?.textContent).toContain(
    "2 other solutions are within Δχ² of the best",
  );
  // The note on exact twins appears because one column is one.
  expect(document.body.textContent).toContain("swapping their valley counts");
  expect(document.body.textContent).toContain("9 of 9 starts refined");
});

test("says when the search found no other solution, and when the budget cut it short", () => {
  render(
    <OtherSolutions
      fit={withEngine({
        alternatives: [],
        varies_between_minima: [],
        multistart_incomplete: true,
      })}
      mode={mode}
      scattering="acPh"
    />,
  );
  expect(screen.queryByRole("table")).toBeNull();
  expect(document.body.textContent).toContain(
    "No other solution within Δχ² = 4 of the best among 9 refined starts",
  );
  expect(screen.getByRole("note").textContent).toContain(
    "a better solution may exist",
  );
});

test("shows nothing for a fit that is not the engine's", () => {
  const { container } = render(
    <OtherSolutions fit={{ status: "idle" }} mode={mode} scattering="acPh" />,
  );
  expect(container.textContent).toBe("");
});

test("rounds a Δχ² that χ²/dof scaled", () => {
  render(
    <OtherSolutions
      fit={withEngine({ alternatives: [], delta_chi2: 27.487660503309396 })}
      mode={mode}
      scattering="acPh"
    />,
  );
  expect(document.body.textContent).toContain("Δχ² = 27,5 of the best");
  expect(document.body.textContent).not.toContain("27,4876");
});

test("points to the range of a net's search only where the table shows one", () => {
  const name = "b3.edge_offset_k";
  const shown = (
    window: [number, number],
    kept = true,
    search: "net" | "grid" = "net",
    reason?: Schema<"NestedOpenReason">["reason"],
  ) => {
    cleanup();
    render(
      <OtherSolutions
        fit={withEngine({
          alternatives: [],
          nested: {
            points: 33,
            refined: 3,
            band_2_kept: kept,
            chi2_far: 120,
            chi2_chosen: 30,
            chi2_threshold: 12,
            searched: { [name]: [0, 5000] },
            window: kept ? { [name]: window } : {},
            window_open: kept ? { [name]: [true, true] } : {},
            elapsed_s: 20,
            search,
            proposals: 32,
            ...(reason === undefined ? {} : { open_reason: { reason } }),
          },
        })}
        mode={mode}
        scattering="acPh"
      />,
    );

    return document.body.textContent;
  };
  expect(shown([1000, 2000])).toContain("lie in the range shown for");
  expect(shown([1000, 1000])).not.toContain("range shown");
  expect(shown([1000, 2000], true, "net", "equal_fit_elsewhere")).not.toContain(
    "range shown",
  );
  expect(shown([1000, 1000])).toContain("Neural net: 32 band 2 layouts");
  expect(shown([0, 0], false)).toContain("Band 2 is not needed");
  // A grid's window reaches its neighbours, so its line stays as it was.
  expect(shown([1000, 1000], true, "grid")).toContain("are the ± range of");
});
