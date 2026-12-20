import { useEffect } from "react";

import { useModels } from "@api/use-models";
import { hasOpenUnitDoubt } from "@data/types";
import { currentGuess, isFitActive, useSessionStore } from "@session/store";
import { STRINGS } from "@strings";

import { guessModel, isNewLoad, runGuess } from "./guess-run";

const { fit: text } = STRINGS;

export function useGuess() {
  const { data: models } = useModels();
  const selection = useSessionStore((state) => state.selection);
  const seebeck = useSessionStore((state) => state.data.seebeck?.measurement);
  const resistivity = useSessionStore(
    (state) => state.data.resistivity?.measurement,
  );
  const hall = useSessionStore((state) => state.data.hall?.measurement);
  // A wrong unit makes the estimate wrong by a factor, so S in doubt waits for a fix.
  const doubted = useSessionStore((state) =>
    hasOpenUnitDoubt(state.data.seebeck),
  );
  const selected = selection.model;
  const model = guessModel(models?.models, selected ?? "", selection);
  const active = useSessionStore((state) => isFitActive(state.fit));
  const pending = useSessionStore((state) => state.guessPending);
  const guess = useSessionStore((state) =>
    state.guess?.model === selected ? currentGuess(state) : null,
  );

  useEffect(() => {
    // Without the descriptions it cannot run yet, so this load still counts when they come.
    // S in doubt does not count as loaded yet, so the estimate comes once it is fixed or confirmed.
    if (model === undefined || models === undefined || doubted || !seebeck)
      return;
    const loads = [
      ["seebeck", seebeck],
      ["resistivity", resistivity],
      ["hall", hall],
    ] as const;
    // Each of these sees every load, so none is left counted as new for later.
    const fresh = loads.map(([quantity, measurement]) =>
      isNewLoad(measurement, `${model.id}:${quantity}`),
    );

    if (fresh.some(Boolean)) {
      void runGuess(model, models.models, seebeck, "automatic");
    }
  }, [model, models, seebeck, resistivity, hall, doubted]);

  const offered = model !== undefined;
  const title = !offered
    ? text.guessUnavailable
    : seebeck === undefined
      ? text.guessNeedsData
      : doubted
        ? text.guessUnitInDoubt
        : text.guessHint;

  return {
    title,
    disabled: !offered || seebeck === undefined || doubted || active || pending,
    run: () => {
      if (
        model !== undefined &&
        models !== undefined &&
        seebeck !== undefined
      ) {
        void runGuess(model, models.models, seebeck);
      }
    },
    outcome: offered ? guess : null,
  };
}
