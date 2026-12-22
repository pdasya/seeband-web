import { useEffect } from "react";

import { fitModeOf } from "@entities/fit-model";
import {
  canonical,
  fitRequest,
  type SessionState,
  useModels,
  useSessionStore,
  withAssumptionsSpelledOut,
} from "@entities/session";
import type { Schema } from "@shared/api";

/** A request's inputs, all but where it starts, which a fit run again from it would change. */
const inputsOf = (request: Schema<"FitApiRequest">): string => {
  const inputs: Partial<Schema<"FitApiRequest">> = { ...request };
  delete inputs.start;

  // With sorted keys, as a file read back need not keep the order its keys were written in.
  return canonical(inputs);
};

type FitInputs = Pick<
  SessionState,
  "selection" | "data" | "interpolation" | "customBounds" | "held"
>;

/** Whether this server would ask for another fit than the restored one, from the same start. */
const differsFromKept = ({
  models,
  kept,
  inputs,
  fitMode,
  fitStartValues,
}: {
  models: readonly Schema<"ModelResponse">[];
  kept: Schema<"FitApiRequest">;
  inputs: FitInputs;
  fitMode: string;
  fitStartValues: Record<string, number>;
}): boolean | null => {
  const { selection } = inputs;
  const built = fitRequest(
    { ...inputs, parameters: { [fitMode]: fitStartValues } },
    models,
  );

  if ("blocked" in built) {
    // Values on their way say nothing yet; a mode or data the fit had and this server lacks do.
    return built.blocked.reason === "interpolating" ? null : true;
  }
  const mode = fitModeOf(
    models.find(({ id }) => id === selection.model),
    fitMode,
  );

  return (
    mode === undefined ||
    inputsOf(withAssumptionsSpelledOut(built.request, mode)) !==
      inputsOf(withAssumptionsSpelledOut(kept, mode))
  );
};

/** The restored fit's request, while the fit on screen is still the restored one. */
const keptRequest = (
  restored: SessionState["restored"],
  fit: SessionState["fit"],
): Schema<"FitApiRequest"> | null => {
  const kept = restored?.request ?? null;

  return restored === null ||
    kept === null ||
    fit.status !== "done" ||
    fit.result !== restored.result
    ? null
    : kept;
};

/**
 * Removes the restored fit once this server's inputs differ, as a newer one can interpolate
 * otherwise.
 */
export const useStaleRestoredFit = () => {
  const { data: models } = useModels();
  const restored = useSessionStore((state) => state.restored);
  const fit = useSessionStore((state) => state.fit);
  const selection = useSessionStore((state) => state.selection);
  const data = useSessionStore((state) => state.data);
  const interpolation = useSessionStore((state) => state.interpolation);
  const customBounds = useSessionStore((state) => state.customBounds);
  const held = useSessionStore((state) => state.held);
  const fitStartValues = useSessionStore((state) => state.fitStartValues);
  const stale = useSessionStore((state) => state.restoredFitStale);

  useEffect(() => {
    const kept = keptRequest(restored, fit);

    if (
      models === undefined ||
      kept === null ||
      selection.fitMode === null ||
      fitStartValues === null
    ) {
      return;
    }

    if (
      differsFromKept({
        models: models.models,
        kept,
        inputs: { selection, data, interpolation, customBounds, held },
        fitMode: selection.fitMode,
        fitStartValues,
      }) === true
    ) {
      stale();
    }
  }, [
    models,
    restored,
    fit,
    selection,
    data,
    interpolation,
    customBounds,
    held,
    fitStartValues,
    stale,
  ]);
};
