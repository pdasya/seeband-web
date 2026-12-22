// @vitest-environment node
import { describe, expect, test } from "vitest";

import { MODELS } from "@e2e/support/models";
import type { SessionData } from "@entities/measurement/@x/session";
import type { Schema } from "@shared/api";

import {
  bandDiagramRequest,
  bandDiagramScope,
  calcRequest,
  derivedBatchRequest,
  derivedRequest,
  kindRequest,
  requestScope,
  rmseGaps,
} from "./live-curves";

const models = MODELS.models as Schema<"ModelResponse">[];

const REQUEST: Schema<"CalcRequest"> = {
  model: "dpb",
  fit_mode: "dpb_s_rho",
  scattering: "acPh",
  parameters: { m_eff: 1 },
  min_temperature_k: 50,
  max_temperature_k: 800,
};

describe("requestScope", () => {
  test("is the same for other values of one curve", () => {
    const scope = requestScope(REQUEST);

    expect(requestScope({ ...REQUEST, parameters: { m_eff: 2 } })).toBe(scope);
    expect(requestScope({ ...REQUEST, min_temperature_k: 60 })).toBe(scope);
    expect(requestScope({ ...REQUEST, band_2_degeneracy: 2 })).toBe(scope);
    expect(
      requestScope({
        ...REQUEST,
        measurements: { seebeck: { temperature_k: [100], values: [1] } },
      }),
    ).toBe(scope);
  });

  test("differs for another curve", () => {
    const scope = requestScope(REQUEST);

    for (const other of [
      { model: "spb" },
      { fit_mode: "dpb_s" },
      { scattering: "dis" },
      { scattering: null },
      { kind: "chemical_potential" as const },
    ]) {
      expect(requestScope({ ...REQUEST, ...other })).not.toBe(scope);
    }
  });

  test("the default kind is the measured one", () => {
    expect(requestScope({ ...REQUEST, kind: "measured" })).toBe(
      requestScope(REQUEST),
    );
  });
});

const STATE = {
  selection: {
    model: "dpb",
    fitMode: "dpb_s_rho",
    scattering: "acPh",
    band1Degeneracy: 1,
    band2Degeneracy: 1,
    minTemperatureK: 50,
    maxTemperatureK: 800,
  },
  parameters: {},
  data: {},
  interpolation: {
    enabled: false,
    loading: false,
    values: {},
    failed: [],
    failure: null,
  },
};

const seebeck = {
  measurement: {
    temperature_k: [100],
    values: [1e-4],
    points: 1,
    min_temperature_k: 100,
    max_temperature_k: 100,
  },
  extrapolated: false,
} as unknown as SessionData;

describe("rmseGaps", () => {
  test("says whether data of this mode are loaded", () => {
    expect(rmseGaps(STATE, models).hasData).toBe(false);
    expect(rmseGaps({ ...STATE, data: { seebeck } }, models).hasData).toBe(
      true,
    );
    expect(
      rmseGaps({ ...STATE, data: { hall: seebeck } }, models).hasData,
    ).toBe(false);
  });
});

describe("calcRequest", () => {
  test("asks for model curves without measurements by default", () => {
    expect(calcRequest(STATE, models)).toMatchObject({
      fit_mode: "dpb_s_rho",
      measurements: {},
      parameters: { m_eff: 1.01 },
    });
    expect(
      calcRequest(
        { ...STATE, selection: { ...STATE.selection, minTemperatureK: null } },
        models,
      ),
    ).toBeNull();
  });

  const data = (temperatures: number[]) =>
    ({
      measurement: {
        temperature_k: temperatures,
        values: temperatures.map((t) => t * 1e-7),
      },
      extrapolated: false,
    }) as unknown as SessionData;
  const restricted = {
    ...STATE,
    selection: {
      ...STATE.selection,
      minTemperatureK: 400,
      maxTemperatureK: 650,
    },
    data: {
      seebeck: data([300, 500, 800]),
      resistivity: data([300, 600, 750]),
    },
  };

  test("a wide curve runs from 1 K to the last measured T, and the RMSE keeps the fit range", () => {
    const request = calcRequest(restricted, models, { wide: true });

    expect(request).toMatchObject({
      min_temperature_k: 1,
      max_temperature_k: 800,
      points: 160,
      measurements: {
        seebeck: { temperature_k: [500] },
        resistivity: { temperature_k: [600] },
      },
    });
    // The default curve follows the fit range, as exports and run comparisons ask.
    expect(calcRequest(restricted, models)).toMatchObject({
      min_temperature_k: 400,
      max_temperature_k: 650,
    });
    expect(calcRequest(restricted, models)?.points).toBeUndefined();
  });

  test("a wide curve reaches a fit range past the data, and caps its points", () => {
    const request = calcRequest(
      {
        ...restricted,
        selection: {
          ...restricted.selection,
          minTemperatureK: 500,
          maxTemperatureK: 900,
        },
      },
      models,
      { wide: true },
    );
    expect(request).toMatchObject({
      min_temperature_k: 1,
      max_temperature_k: 900,
      points: 113,
    });
    expect(
      calcRequest(
        {
          ...restricted,
          selection: {
            ...restricted.selection,
            minTemperatureK: 500,
            maxTemperatureK: 510,
          },
        },
        models,
        { wide: true },
      )?.points,
    ).toBe(400);
  });

  test("with no data, a wide curve is the fit range", () => {
    expect(calcRequest(STATE, models, { wide: true })).toMatchObject({
      min_temperature_k: 50,
      max_temperature_k: 800,
    });
    expect(calcRequest(STATE, models, { wide: true })?.points).toBeUndefined();
  });
});

describe("bandDiagramRequest", () => {
  test("holds the mode's values and degeneracies, and needs no data", () => {
    const request = bandDiagramRequest(
      {
        ...STATE,
        data: {},
        parameters: { dpb_s_rho: { band_gap: 500 } },
        selection: {
          ...STATE.selection,
          band1Degeneracy: 2,
          band2Degeneracy: 3,
        },
      },
      models,
    );

    expect(request).toMatchObject({
      model: "dpb",
      fit_mode: "dpb_s_rho",
      band_1_degeneracy: 2,
      band_2_degeneracy: 3,
    });
    expect(request?.parameters.band_gap).toBe(500);
    expect(request?.parameters.m_eff).toBe(1.01);
  });

  test("is null with no mode, or a disabled one", () => {
    expect(bandDiagramRequest(STATE, undefined)).toBeNull();
    expect(
      bandDiagramRequest(
        {
          ...STATE,
          selection: {
            ...STATE.selection,
            model: "spb",
            fitMode: "spb_s_rho_rh",
          },
        },
        models.map((model) => ({
          ...model,
          fit_modes: model.fit_modes.map((mode) =>
            mode.id === "spb_s_rho_rh" ? { ...mode, disabled: true } : mode,
          ),
        })),
      ),
    ).toBeNull();
  });
});

describe("derivedBatchRequest", () => {
  test("asks for each kind what its own request would", () => {
    const state = { ...STATE, data: { seebeck } };
    const batch = derivedBatchRequest(
      state,
      models,
      ["thermal_conductivity", "lorenz_number"],
      { wide: true },
    );

    expect(batch?.kinds).toEqual(["thermal_conductivity", "lorenz_number"]);

    if (batch === null) {
      return;
    }
    for (const kind of ["thermal_conductivity", "lorenz_number"] as const) {
      expect(kindRequest(batch, kind)).toEqual(
        derivedRequest(state, models, kind, { wide: true }),
      );
    }
  });

  test("asks nothing for no kind", () => {
    expect(derivedBatchRequest(STATE, models, [])).toBeNull();
  });
});

describe("bandDiagramScope", () => {
  test("follows the model and mode, not the values", () => {
    const base = {
      model: "dpb",
      fit_mode: "dpb_s",
      parameters: { m_eff: 1 },
    };
    expect(bandDiagramScope({ ...base, parameters: { m_eff: 2 } })).toBe(
      bandDiagramScope(base),
    );
    expect(bandDiagramScope({ ...base, band_2_degeneracy: 2 })).toBe(
      bandDiagramScope(base),
    );
    expect(bandDiagramScope({ ...base, fit_mode: "dpb_s_rho" })).not.toBe(
      bandDiagramScope(base),
    );
    expect(bandDiagramScope({ ...base, model: "spb" })).not.toBe(
      bandDiagramScope(base),
    );
  });
});
