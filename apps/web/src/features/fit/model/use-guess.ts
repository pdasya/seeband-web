import { useEffect } from "react";

import { hasOpenUnitDoubt } from "@entities/measurement";
import {
  currentGuess,
  isFitActive,
  SESSION_STRINGS,
  useModels,
  useSessionStore,
} from "@entities/session";

import { guessModel, isNewLoad, runGuess } from "./guess-run";

const { fit: text } = SESSION_STRINGS;

const guessTitle = ({
  offered,
  loaded,
  doubted,
  neural,
}: {
  offered: boolean;
  loaded: boolean;
  doubted: boolean;
  neural: boolean;
}): string => {
  if (!offered) {
    return text.guessUnavailable;
  }

  if (!loaded) {
    return text.guessNeedsData;
  }

  if (doubted) {
    return text.guessUnitInDoubt;
  }

  return neural ? text.guessNeuralHint : text.guessHint;
};

export const useGuess = () => {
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
    if (model === undefined || models === undefined || doubted || !seebeck) {
      return;
    }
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
  // Explicit DPB starts from the neural net (`seeband_core.smart_start.net_start`).
  const neural = model?.id === "dpb";
  const loaded = seebeck !== undefined;
  const title = guessTitle({ offered, loaded, doubted, neural });

  return {
    neural,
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
};
