import { describe, expect, test } from "vitest";

import { redactBody } from "./redact";

describe("a body in a report", () => {
  test("keeps parameters, modes and codes, and only counts measured values", () => {
    const body = {
      model: "dpb",
      fit_mode: "dpb_s",
      parameters: { m_eff: 0.5, fermi_energy: -50 },
      measurements: {
        seebeck: { temperature_k: [100, 200, 300], values: [1e-4, null, 2e-4] },
      },
      kinds: ["measured", "seebeck_by_band"],
      issues: [{ code: "zero_measured_value", temperature_k: [300] }],
    };

    expect(JSON.parse(redactBody(JSON.stringify(body)))).toEqual({
      model: "dpb",
      fit_mode: "dpb_s",
      parameters: { m_eff: 0.5, fermi_energy: -50 },
      measurements: {
        seebeck: {
          temperature_k: "[3 values omitted]",
          values: "[3 values omitted]",
        },
      },
      kinds: ["measured", "seebeck_by_band"],
      issues: [
        { code: "zero_measured_value", temperature_k: "[1 values omitted]" },
      ],
    });
  });

  test("leaves out a file's text and a table's rows and cells", () => {
    const parsed = {
      text: "T [K]\tS [V/K]\n300\t1e-4\n",
      headers: ["T [K]", "S [V/K]"],
      preview: [
        [300, 1e-4],
        [400, 2e-4],
      ],
      preview_text: [["300", "1e-4"]],
      errors: [{ code: "few_rows", line: null }],
    };

    expect(JSON.parse(redactBody(JSON.stringify(parsed)))).toEqual({
      text: "[23 characters omitted]",
      headers: "[omitted]",
      preview: "[2 values omitted]",
      preview_text: "[omitted]",
      errors: [{ code: "few_rows", line: null }],
    });
  });

  test("leaves out a sweep's sample point and any list holding a number", () => {
    const body = {
      point: { seebeck_v_per_k: 1e-4, hall_concentration_per_cm3: 2e19 },
      mixed: [1, "a"],
      names: ["a", "b"],
      min_temperature_k: 50,
    };

    expect(JSON.parse(redactBody(JSON.stringify(body)))).toEqual({
      point: "[omitted]",
      mixed: "[2 values omitted]",
      names: ["a", "b"],
      min_temperature_k: 50,
    });
  });

  test("keeps empty lists and gives text that is not JSON as its length", () => {
    expect(redactBody('{"details":[]}')).toBe('{"details":[]}');
    expect(redactBody("not json")).toBe("[8 characters omitted]");
  });
});
