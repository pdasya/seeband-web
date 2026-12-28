import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";

import {
  NEW_DPB,
  offersExplicitDpb,
  parameterValues,
  settingsFor,
} from "@entities/fit-model";
import type { SessionData } from "@entities/measurement";
import {
  holdsFiles,
  readsFiles,
  useModels,
  useSessionStore,
} from "@entities/session";
import {
  apiClient,
  demoQuery,
  QUANTITIES,
  type Quantity,
  type Schema,
  unwrap,
} from "@shared/api";

/** As a file would hold them, since interpolating sends a file's text to the API again. */
export const demoText = ({
  temperature_k: rows,
  values,
}: Schema<"MeasurementResponse">): string =>
  rows.map((row, index) => `${row} ${values[index]}`).join("\n");

export const demoEntries = (
  demo: Schema<"DemoResponse">,
): [Quantity, SessionData][] =>
  QUANTITIES.flatMap((quantity) => {
    const measurement = demo.measurements[quantity];

    return measurement === undefined
      ? []
      : [
          [
            quantity,
            {
              measurement,
              source: { kind: "demo", messageKey: demo.message_key },
              extrapolated: false,
              text: demoText(measurement),
            },
          ] as [Quantity, SessionData],
        ];
  });

interface ConvertedSource {
  configuration: Schema<"ConvertedDpbPoint">["band_configuration"];
  mu300K: number;
  band1: number;
  band2: number;
}

const sourceValues = (
  mode: Schema<"FitModeResponse">,
  demo: Schema<"DemoResponse">,
) => {
  const values = {
    ...parameterValues(mode, undefined),
    ...demo.true_parameters,
  };
  const mass = values.m1;

  if (mass === undefined || mass <= 0) {
    throw new Error("Synthetic source mass unavailable");
  }

  return { values, mass };
};

/** μ at 300 K does not depend on the source's m₁, which only R_H can give and is left to the fit. */
const convertedSource = async (
  demo: Schema<"DemoResponse">,
  signal: AbortSignal | undefined,
): Promise<ConvertedSource> => {
  const legacy = await unwrap(
    apiClient.GET("/api/models", { signal: signal ?? null }),
  );
  const mode = legacy.models
    .find(({ id }) => id === demo.model)
    ?.fit_modes.find(({ id }) => id === demo.fit_mode);

  if (!mode) {
    throw new Error("Synthetic source mode unavailable");
  }
  const { values, mass } = sourceValues(mode, demo);
  const band1 = mode.degeneracy?.band_1_default ?? 1;
  const band2 = mode.degeneracy?.band_2_default ?? 1;
  const point = await unwrap(
    apiClient.POST("/api/dpb/migrate", {
      body: {
        parameters: values,
        m1: mass,
        band_1_degeneracy: band1,
        band_2_degeneracy: band2,
      },
      signal: signal ?? null,
    }),
  );

  return {
    configuration: point.band_configuration,
    mu300K: point.mu_300_k,
    band1,
    band2,
  };
};

type SessionState = ReturnType<typeof useSessionStore.getState>;

/** Anything the user did while the source was converted wins over the demo. */
const changedMeanwhile = (
  before: SessionState,
  current: SessionState,
): boolean =>
  holdsFiles(current) ||
  readsFiles(current) ||
  current.data !== before.data ||
  current.selection !== before.selection ||
  current.parameters !== before.parameters ||
  current.customBounds !== before.customBounds ||
  current.held !== before.held ||
  current.interpolation !== before.interpolation;

const explicitSelection = (converted: ConvertedSource | null) =>
  converted
    ? {
        parameterization: NEW_DPB,
        bandConfiguration: converted.configuration,
        netElectronDensityPerM3: undefined,
        carrierType: undefined,
        legacySource: undefined,
        band1Degeneracy: converted.band1,
        band2Degeneracy: converted.band2,
        fitAbsoluteMass: undefined,
        bandOffsetSlopeEvPerK: undefined,
      }
    : {};

const setConvertedParameters = (
  state: SessionState,
  model: Schema<"ModelResponse">,
  { mu300K }: ConvertedSource,
): void => {
  // Each mode gets its values here, so none is shared from another.
  for (const mode of model.fit_modes) {
    state.setParameters(
      mode.id,
      {
        ...Object.fromEntries(
          Object.entries(state.parameters[mode.id] ?? {}).filter(
            ([name]) =>
              name !== "m1" &&
              mode.parameters.some((parameter) => parameter.name === name),
          ),
        ),
        mu_300_k: mu300K,
      },
      [],
      [],
    );
  }
};

const selectDemoModel = ({
  state,
  demo,
  model,
  converted,
}: {
  state: SessionState;
  demo: Schema<"DemoResponse">;
  model: Schema<"ModelResponse">;
  converted: ConvertedSource | null;
}): void => {
  state.setSelection({
    model: model.id,
    ...settingsFor(model, {
      fitMode: demo.fit_mode,
      scattering: demo.scattering,
    }),
    ...explicitSelection(converted),
  });

  if (converted) {
    setConvertedParameters(state, model, converted);
  }
};

/** Files of the user's are never replaced, or mixed with the demo. */
export const applyDemo = async (
  demo: Schema<"DemoResponse">,
  models: readonly Schema<"ModelResponse">[],
  signal?: AbortSignal,
) => {
  const state = useSessionStore.getState();

  if (holdsFiles(state) || readsFiles(state)) {
    return;
  }
  const model = models.find(({ id }) => id === demo.model);
  const converted =
    model && offersExplicitDpb(model)
      ? await convertedSource(demo, signal)
      : null;

  if (signal?.aborted || changedMeanwhile(state, useSessionStore.getState())) {
    return;
  }
  // Interpolating a table needs its text, so the demo's slots must be the ones on screen.
  state.setDataMode("separate");

  if (model !== undefined) {
    selectDemoModel({ state, demo, model, converted });
  }
  for (const [quantity, data] of demoEntries(demo)) {
    state.setData(quantity, data);
  }
};

/** Values set for the demo would start the next file's fit; with a file of the user's they stay. */
export const clearDemo = (): void => {
  const { data, removeData } = useSessionStore.getState();

  for (const quantity of QUANTITIES) {
    if (data[quantity]?.source.kind === "demo") {
      removeData(quantity);
    }
  }
  const state = useSessionStore.getState();

  if (holdsFiles(state) || readsFiles(state)) {
    return;
  }
  const modes = new Set(
    [state.parameters, state.held, state.customBounds].flatMap(Object.keys),
  );
  for (const mode of modes) {
    state.resetParameters(mode, []);
  }
};

/**
 * The address then drops the request, so coming back cannot replace the user's work; a failure
 * keeps it for a retry.
 */
export const useDemoData = () => {
  const [params, setParams] = useSearchParams();
  const [initializationFailed, setInitializationFailed] = useState(false);
  const wanted = params.get("demo") === "1";
  const { data: models, isError: modelsFailed } = useModels();
  const { data: demo, isError: demoFailed } = useQuery({
    ...demoQuery,
    enabled: wanted,
  });
  const descriptions = models?.models;
  // The model panel sets the first selection, which would replace this one if it came after it.
  const selected = useSessionStore((state) => state.selection.model !== null);

  useEffect(() => {
    if (
      wanted &&
      selected &&
      demo !== undefined &&
      descriptions !== undefined
    ) {
      const controller = new AbortController();
      void applyDemo(demo, descriptions, controller.signal)
        .then(() => {
          if (controller.signal.aborted) {
            return;
          }
          setParams(
            (current) => {
              const next = new URLSearchParams(current);
              next.delete("demo");

              return next;
            },
            { replace: true },
          );
        })
        .catch(() => {
          if (!controller.signal.aborted) {
            setInitializationFailed(true);
          }
        });

      return () => controller.abort();
    }

    return undefined;
  }, [wanted, selected, demo, descriptions, setParams]);

  const failed = wanted && (demoFailed || modelsFailed || initializationFailed);

  return { wanted, loading: wanted && !failed, failed };
};
