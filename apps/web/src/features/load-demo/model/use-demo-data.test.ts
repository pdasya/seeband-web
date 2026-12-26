// @vitest-environment node
import { describe, expect, test } from "vitest";

import { DEMO as EXAMPLE } from "@e2e/support/models";
import type { Schema } from "@shared/api";

import { demoEntries, demoText } from "./use-demo-data";

const DEMO = EXAMPLE as unknown as Schema<"DemoResponse">;

/** An answer of the client, as openapi-fetch gives it. */
const answered = (data: unknown) =>
  Promise.resolve({ data, response: new Response() }) as never;

describe("demoText", () => {
  test("holds each row, with numbers that read back exactly", () => {
    const measurement = {
      temperature_k: [50, 75.5],
      values: [1.2345678901234e-5, -3e-7],
    } as Schema<"MeasurementResponse">;

    const lines = demoText(measurement).split("\n");

    expect(lines).toHaveLength(2);
    const [temperature, value] = (lines[0] ?? "").split(" ");
    expect(Number(temperature)).toBe(50);
    expect(Number(value)).toBe(1.2345678901234e-5);
    expect(lines[1]).toBe("75.5 -3e-7");
  });
});

describe("demoEntries", () => {
  test("labels each quantity with the demo's own message", () => {
    const entries = demoEntries(DEMO);

    expect(entries.map(([quantity]) => quantity)).toEqual([
      "seebeck",
      "resistivity",
      "hall",
    ]);
    for (const [quantity, entry] of entries) {
      expect(entry.source).toEqual({
        kind: "demo",
        messageKey: DEMO.message_key,
      });
      expect(entry.measurement).toBe(DEMO.measurements[quantity]);
      expect(entry.extrapolated).toBe(false);
      expect(entry.text.split("\n")).toHaveLength(entry.measurement.points);
    }
  });

  test("leaves out what the demo does not hold", () => {
    const measurements = { ...DEMO.measurements };
    delete measurements.hall;
    expect(
      demoEntries({ ...DEMO, measurements }).map(([quantity]) => quantity),
    ).toEqual(["seebeck", "resistivity"]);
  });
});

describe("explicit synthetic demo initialization", () => {
  test("opens a session filled by μ at 300 K with the synthetic reference filling, and m₁ at its default", async () => {
    const { applyDemo } = await import("./use-demo-data");
    const { apiClient } = await import("@shared/api");
    const { useSessionStore } = await import("@entities/session");
    const { MODELS } = await import("@e2e/support/models");
    const { vi } = await import("vitest");
    const original = useSessionStore.getState();
    const legacy = MODELS.models as Schema<"ModelResponse">[];
    const models = legacy.map((model) =>
      model.id !== "dpb"
        ? model
        : {
            ...model,
            fit_modes: model.fit_modes.map((mode) => ({
              ...mode,
              parameters: mode.parameters.map((parameter) => ({
                ...parameter,
                name:
                  parameter.name === "m_eff"
                    ? "mass_ratio"
                    : parameter.name === "band_gap"
                      ? "band_offset_k"
                      : parameter.name,
              })),
            })),
          },
    );
    const registry = vi
      .spyOn(apiClient, "GET")
      .mockReturnValue(
        answered({ models: legacy } as Schema<"ModelsResponse">),
      );
    const convert = vi.spyOn(apiClient, "POST").mockReturnValue(
      answered({
        parameterization: "explicit_density_v1",
        band_configuration: "vb_cb",
        net_electron_density_per_m3: -3e24,
        parameters: { m1: 1.4, mass_ratio: 1.2, band_offset_k: 800 },
        mu_300_k: -61,
      }),
    );
    try {
      useSessionStore.setState({
        selection: {
          ...original.selection,
          model: "dpb",
          parameterization: "explicit_density_v1",
          netElectronDensityPerM3: -2e24,
          legacySource: "Archived fit",
          bandOffsetSlopeEvPerK: 2e-4,
        },
        parameters: { [DEMO.fit_mode]: { m1: 5 } },
      });
      await applyDemo(DEMO, models);
      const state = useSessionStore.getState();
      expect(convert).toHaveBeenCalledWith("/api/dpb/migrate", {
        body: expect.objectContaining({
          m1: 1.4,
          band_1_degeneracy: 1,
          band_2_degeneracy: 1,
        }) as unknown,
        signal: null,
      });
      expect(state.selection).toMatchObject({
        parameterization: "explicit_potential_v1",
        bandConfiguration: "vb_cb",
      });
      expect(state.selection.netElectronDensityPerM3).toBeUndefined();
      expect(state.selection.carrierType).toBeUndefined();
      expect(state.selection.legacySource).toBeUndefined();
      expect(state.selection.bandOffsetSlopeEvPerK).toBeUndefined();
      expect(state.parameters[DEMO.fit_mode]).toEqual({ mu_300_k: -61 });
      expect(state.guessedParameters).toEqual({});
      expect(state.data.seebeck?.source.kind).toBe("demo");
      useSessionStore.setState(original, true);
      let deliver: (point: Schema<"ConvertedDpbPoint">) => void = () =>
        undefined;
      convert.mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            deliver = (data) => {
              resolve({ data, response: new Response() } as never);
            };
          }) as never,
      );
      const hydration = applyDemo(DEMO, models);
      await vi.waitFor(() => expect(convert).toHaveBeenCalledTimes(2));
      useSessionStore
        .getState()
        .setParameter(DEMO.fit_mode, "mass_ratio", 2.3, []);
      deliver({
        parameterization: "explicit_density_v1",
        band_configuration: "vb_cb",
        net_electron_density_per_m3: -3e24,
        parameters: { m1: 1.4 },
        mu_300_k: -61,
      });
      await hydration;
      expect(
        useSessionStore.getState().parameters[DEMO.fit_mode]?.mass_ratio,
      ).toBe(2.3);
      expect(useSessionStore.getState().data).toEqual({});
      useSessionStore.setState(original, true);
      convert.mockRejectedValueOnce(new Error("Conversion unavailable"));
      await expect(applyDemo(DEMO, models)).rejects.toThrow(
        "Conversion unavailable",
      );
      expect(useSessionStore.getState().data).toEqual({});
    } finally {
      registry.mockRestore();
      convert.mockRestore();
      useSessionStore.setState(original, true);
    }
  });
});

describe("clearDemo", () => {
  test.each([
    ["resets every mode's values, bounds and holds", false],
    ["keeps them beside a file of the user's", true],
  ])("%s", async (_, withFile) => {
    const { clearDemo } = await import("./use-demo-data");
    const { useSessionStore } = await import("@entities/session");
    const original = useSessionStore.getState();
    const [seebeck, ...others] = demoEntries(DEMO);

    if (seebeck === undefined) {
      throw new Error("The demo holds S");
    }
    const parameters = { dpb_s: { m1: 1.4 }, dpb_s_rho_rh: { m1: 1.404 } };
    const held = { dpb_s_rho_rh: ["m1"] };
    const customBounds = { dpb_s_rho: { A: { lower: 1, upper: 2 } } };
    try {
      useSessionStore.setState({
        data: Object.fromEntries([
          withFile
            ? [
                "seebeck",
                { ...seebeck[1], source: { kind: "file", name: "mine.txt" } },
              ]
            : seebeck,
          ...others,
        ]),
        parameters,
        held,
        customBounds,
      });

      clearDemo();

      const state = useSessionStore.getState();
      expect(Object.keys(state.data)).toEqual(withFile ? ["seebeck"] : []);
      expect(state.parameters).toEqual(withFile ? parameters : {});
      expect(state.held).toEqual(withFile ? held : {});
      expect(state.customBounds).toEqual(withFile ? customBounds : {});
    } finally {
      useSessionStore.setState(original, true);
    }
  });
});
