// @vitest-environment node
import { describe, expect, test } from "vitest";

import { MODELS } from "@e2e/support/models";
import type { Schema } from "@shared/api";

import { SESSION_STRINGS } from "../config/strings";
import { fitLog } from "./fit-log";
import { notDeterminedNote } from "./open-reason";
import { fitEndNote } from "./result-summary";

const K_PER_EV = 11604.518;
const { endNotes } = SESSION_STRINGS.fit;

const mode = (MODELS.models as Schema<"ModelResponse">[])
  .flatMap(({ fit_modes: modes }) => modes)
  .find(({ id }) => id === "dpb_s_rho") as Schema<"FitModeResponse">;
const offset = {
  ...mode.parameters[0],
  name: "band_offset_k",
  display_unit: "eV",
  display_factor: 1 / K_PER_EV,
  display_scale: 1,
  fit_scale: 1,
} as Schema<"ParameterResponse">;
const explicitMode = {
  ...mode,
  parameters: [
    offset,
    { ...offset, name: "mass_ratio", display_unit: "", display_factor: 1 },
  ],
};

const RANGES = {
  band_offset_k: [0.03 * K_PER_EV, 3 * K_PER_EV],
  mass_ratio: [0.1, 10],
} as const;
const LAYOUT = { band_offset_k: 0.39 * K_PER_EV, mass_ratio: 0.3 };

const result = (
  open_reason: Schema<"NestedOpenReason"> | null,
  searched: Partial<typeof RANGES> = RANGES,
  start = "refined",
) =>
  ({
    status: "not_determined",
    diagnostics: {
      engine: {
        errors: {},
        alternatives: [{ start }],
        nested: { search: "net", searched, open_reason },
      },
    },
  }) as unknown as Schema<"FitResponse">;

describe("notDeterminedNote", () => {
  test.each([
    [0, 0, true, true],
    [0.2, 0, true, false],
    [0, 0.03, true, false],
    [0, 0, false, false],
  ])(
    "a gap of %d eV with the search from %d eV, band 2 kept: %s, says that less was not tried: %s",
    (gap, from, kept, says) => {
      const fit = {
        status: "not_determined",
        parameters: { band_offset_k: gap * K_PER_EV },
        diagnostics: {
          engine: {
            nested: {
              search: "net",
              band_2_kept: kept,
              searched: { band_offset_k: [from * K_PER_EV, 1.3 * K_PER_EV] },
              open_reason: { reason: "range_not_checked" },
            },
          },
        },
      } as unknown as Schema<"FitResponse">;

      expect(
        notDeterminedNote(fit, explicitMode).endsWith(
          "Δ at 300 K is 0, the edge of the search: Δ < 0 was not tried.",
        ),
      ).toBe(says);
    },
  );

  test.each<[Schema<"NestedOpenReason">, string]>([
    [
      { reason: "bounds_hold_band", bands: [2] },
      "Band 2 is not needed, but its bounds keep it close enough to change the curves.",
    ],
    [
      { reason: "bounds_hold_band", bands: [2, 3] },
      "Bands 2 and 3 are not needed, but their bounds keep them close enough to change the curves.",
    ],
    [
      { reason: "band_2_not_needed" },
      "Band 2 is not needed, so Δ and m₂/m₁ have no meaning here.",
    ],
    [
      { reason: "range_not_checked" },
      "Δ and m₂/m₁: range not checked. The best fit is one of the starting layouts; refining did not improve it.",
    ],
    [
      { reason: "range_to_search_edge", parameter: "mass_ratio" },
      "m₂/m₁: range open. χ² of S (and R_H) stays as good up to the edge of the search (0,1 … 10).",
    ],
    [
      {
        reason: "range_past_steps",
        parameter: "band_offset_k",
        checked: [0.08 * K_PER_EV, 0.32 * K_PER_EV],
      },
      "Δ: range open. χ² of S (and R_H) stays as good as far as it was checked (0,08 … 0,32 eV).",
    ],
    [
      { reason: "range_wide", parameter: "mass_ratio" },
      "m₂/m₁: not determined. Values more than 0.05 eV or a factor of 1.4 from the answer fit S (and R_H) about as well; ρ may fit worse there.",
    ],
    [
      { reason: "range_check_cut_short" },
      "The range of Δ and m₂/m₁ was only partly checked, so whether the data determine them is open.",
    ],
    [
      { reason: "profile_fit_failed", parameter: "band_offset_k" },
      "Δ: range not found, as a fit on the way failed.",
    ],
    [
      { reason: "lower_fit_found", layout: LAYOUT },
      "A layout with a lower χ² was found while checking the range (Δ 0,39 eV, m₂/m₁ 0,3).",
    ],
    [
      { reason: "equal_fit_elsewhere", layout: LAYOUT },
      "Another layout fits as well (Δ 0,39 eV, m₂/m₁ 0,3).",
    ],
  ])("says why: %j", (reason, text) => {
    expect(notDeterminedNote(result(reason), explicitMode)).toBe(text);
  });

  test("names only what the fit was free to place", () => {
    const free = { mass_ratio: RANGES.mass_ratio };
    expect(
      notDeterminedNote(
        result({ reason: "band_2_not_needed" }, free),
        explicitMode,
      ),
    ).toBe("Band 2 is not needed, so m₂/m₁ has no meaning here.");
  });

  test("keeps the general text where the core gives no reason", () => {
    expect(notDeterminedNote(result(null), explicitMode)).toBe(
      endNotes.notDetermined,
    );
  });

  test("puts a tie of the carrier types first", () => {
    expect(
      notDeterminedNote(
        result({ reason: "range_not_checked" }, RANGES, "type p"),
        explicitMode,
      ),
    ).toBe(endNotes.typesTie);
  });

  test("is the end of the fit log and the note under the results", () => {
    const fit = {
      status: "done",
      result: result({ reason: "profile_fit_failed", parameter: "mass_ratio" }),
    } as const;
    const text = "m₂/m₁: range not found, as a fit on the way failed.";
    const log = fitLog({
      mode: explicitMode,
      scattering: "acPh",
      fit,
      startNet: null,
    });
    expect(log.at(-1)?.text).toBe(text);
    expect(fitEndNote(fit, explicitMode)).toBe(text);
  });
});
