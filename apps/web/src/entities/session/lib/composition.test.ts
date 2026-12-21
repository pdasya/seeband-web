// @vitest-environment node
import { describe, expect, test } from "vitest";

import { MODELS, THREE_BAND_MODELS } from "@e2e/support/models";
import {
  bandInputs,
  compositionBands,
  compositionInputs,
  DEFAULT_BANDS,
  DEFAULT_KANE_BANDS,
  hasValidValleys,
  type Selection,
} from "@entities/fit-model/@x/session";
import type { SessionData } from "@entities/measurement/@x/session";
import { joinModels, type Schema } from "@shared/api";

import { fitRequest } from "./fit-request";
import {
  bandDiagramRequest,
  bandDiagramScope,
  calcRequest,
  requestScope,
} from "./live-curves";

const models = joinModels(
  MODELS as Schema<"ModelsResponse">,
  THREE_BAND_MODELS as Schema<"ModelsResponse">,
)?.models as Schema<"ModelResponse">[];

const entry = (temperature_k: number[]) =>
  ({
    measurement: {
      temperature_k,
      values: temperature_k.map(() => 1e-4),
      points: temperature_k.length,
    },
    extrapolated: false,
  }) as unknown as SessionData;

const SELECTION: Selection = {
  model: "tpb",
  // DPB's own settings, which three bands keep for a way back and do not send.
  parameterization: "explicit_fermi_v1",
  bandConfiguration: "vb_cb",
  bands: [
    { type: "vb", valleys: 2 },
    { type: "cb", valleys: 1 },
    { type: "vb", valleys: 6 },
  ],
  fitMode: "tpb_s_rho",
  scattering: "acPh",
  // A two-band choice left behind, which three bands must not send.
  band1Degeneracy: 4,
  band2Degeneracy: 3,
  minTemperatureK: 50,
  maxTemperatureK: 800,
};

const STATE = {
  selection: SELECTION,
  parameters: {},
  customBounds: {},
  held: {},
  data: { seebeck: entry([100, 300]), resistivity: entry([100, 300]) },
  interpolation: {
    enabled: false,
    loading: false,
    values: {},
    failed: [],
    failure: null,
  },
};

describe("composition", () => {
  test("starts from VB, CB and VB with one valley each, as copies", () => {
    const bands = compositionBands({ model: "tpb" });
    expect(bands).toEqual(DEFAULT_BANDS);
    const [first] = bands;

    if (first === undefined) {
      throw new Error("no band");
    }
    first.valleys = 5;
    expect(DEFAULT_BANDS[0]?.valleys).toBe(1);
  });

  test("Kane + parabolic starts from a Kane VB and a parabolic VB, and sends both", () => {
    expect(compositionBands({ model: "kpb" })).toEqual(DEFAULT_KANE_BANDS);
    // Three bands left from TPB are not Kane + parabolic's.
    expect(
      compositionBands({ model: "kpb", bands: [...DEFAULT_BANDS] }),
    ).toEqual(DEFAULT_KANE_BANDS);
    const bands = [
      { type: "cb" as const, valleys: 4, shape: "parabolic" as const },
      { type: "vb" as const, valleys: 1, shape: "kane" as const },
    ];
    expect(compositionInputs({ model: "kpb", bands })).toEqual({
      parameterization: "band_composition_v1",
      bands,
    });
  });

  test("waits for a positive integer valley count, and rounds none", () => {
    expect(hasValidValleys(SELECTION)).toBe(true);
    for (const valleys of [0, -1, 1.5, Number.NaN]) {
      expect(
        hasValidValleys({
          model: "tpb",
          bands: [
            { type: "vb", valleys },
            { type: "cb", valleys: 1 },
            { type: "vb", valleys: 1 },
          ],
        }),
      ).toBe(false);
    }
  });

  test("three bands send their bands, and DPB its own inputs", () => {
    expect(bandInputs(SELECTION)).toEqual({
      parameterization: "band_composition_v1",
      bands: SELECTION.bands,
    });
    expect(
      bandInputs({
        ...SELECTION,
        model: "dpb",
        parameterization: "explicit_fermi_v1",
        bandConfiguration: "vb_cb",
      }),
    ).toEqual({
      parameterization: "explicit_fermi_v1",
      band_configuration: "vb_cb",
    });
    expect(bandInputs({ ...SELECTION, model: "spb" })).toEqual({});
  });
});

describe("three-band requests", () => {
  test("the list of three bands joins the end of the other", () => {
    expect(models.map(({ id }) => id)).toEqual([
      "spb",
      "dpb",
      "skb",
      "tpb",
      "kpb",
    ]);
    expect(
      joinModels(
        MODELS as Schema<"ModelsResponse">,
        MODELS as Schema<"ModelsResponse">,
      ),
    ).toBe(MODELS);
  });

  test("curves send the bands and no two-band degeneracy", () => {
    const request = calcRequest(STATE, models);
    expect(request).toMatchObject({
      model: "tpb",
      parameterization: "band_composition_v1",
      bands: SELECTION.bands,
      fit_mode: "tpb_s_rho",
    });
    expect(request).not.toHaveProperty("band_1_degeneracy");
    expect(request).not.toHaveProperty("band_2_degeneracy");
    expect(request).not.toHaveProperty("band_configuration");
  });

  test("other bands are another curve, which must not pass for this one", () => {
    const request = calcRequest(STATE, models);
    const other = calcRequest(
      {
        ...STATE,
        selection: {
          ...SELECTION,
          bands: [
            { type: "vb", valleys: 2 },
            { type: "cb", valleys: 1 },
            { type: "cb", valleys: 6 },
          ],
        },
      },
      models,
    );

    if (request === null || other === null) {
      throw new Error("no request");
    }
    expect(requestScope(request)).not.toBe(requestScope(other));
    const diagram = bandDiagramRequest(STATE, models);

    if (diagram === null) {
      throw new Error("no diagram");
    }
    expect(diagram).toMatchObject({ bands: SELECTION.bands });
    expect(bandDiagramScope(diagram)).toContain("band_composition_v1");
  });

  test("an invalid valley count sends nothing, and blocks the fit", () => {
    const state = {
      ...STATE,
      selection: {
        ...SELECTION,
        bands: [
          { type: "vb" as const, valleys: 0 },
          { type: "cb" as const, valleys: 1 },
          { type: "vb" as const, valleys: 1 },
        ],
      },
    };
    expect(calcRequest(state, models)).toBeNull();
    expect(bandDiagramRequest(state, models)).toBeNull();
    expect(fitRequest(state, models)).toEqual({
      blocked: { reason: "invalid_valleys" },
    });
  });

  test("a fit uses the joint method, with the bands", () => {
    const answer = fitRequest({ ...STATE, selection: SELECTION }, models);

    if (!("request" in answer)) {
      throw new Error("blocked");
    }
    expect(answer.request).toMatchObject({
      algorithm: "fit-engine-v1",
      model: "tpb",
      parameterization: "band_composition_v1",
      bands: SELECTION.bands,
    });
    expect(answer.request).not.toHaveProperty("band_1_degeneracy");
    expect(answer.request).not.toHaveProperty("measured_points");
  });

  test("with interpolation, a fit counts each quantity as its measured points", () => {
    const grid = {
      temperature_k: [100, 150, 200, 250, 300],
      extrapolated: false,
    };
    const answer = fitRequest(
      {
        ...STATE,
        selection: SELECTION,
        interpolation: {
          ...STATE.interpolation,
          enabled: true,
          values: {
            seebeck: { ...grid, values: [1, 2, 3, 4, 5] },
            resistivity: { ...grid, values: [1, 2, 3, 4, 5] },
          },
        },
      } as never,
      models,
    );

    if (!("request" in answer)) {
      throw new Error("blocked");
    }
    expect(answer.request.measurements.seebeck?.values).toHaveLength(5);
    expect(answer.request.measured_points).toEqual({
      seebeck: 2,
      resistivity: 2,
    });
  });
});
