import { useEffect, useMemo, useRef, useState } from "react";

import { fitModeOf } from "@entities/fit-model";
import {
  assumptionsKey,
  type FitAssumptions,
  fitAssumptions,
  type FitBlocker,
  fitInputsKey,
  fitRequest,
  isFitActive,
  type SessionState,
  startsOutsideBounds,
  useModels,
  useSessionStore,
} from "@entities/session";
import { type Schema } from "@shared/api";

import { runFit, stopFit } from "./fit-run";
import { dropGuess } from "./guess-run";

type Models = readonly Schema<"ModelResponse">[] | undefined;
type FitRequest = ReturnType<typeof fitRequest>;

const fitBlocker = (
  prepared: FitRequest,
  outside: string[],
): FitBlocker | null => {
  if ("blocked" in prepared) {
    return prepared.blocked;
  }

  return outside.length > 0
    ? { reason: "start_outside_bounds", parameters: outside }
    : null;
};

/** Run after the review, from the store as it is now, so that a bound committed as focus left it counts. */
const acceptNowAndRun = (models: Models): void => {
  const now = useSessionStore.getState();
  const nowModel = models?.find(({ id }) => id === now.selection.model);
  const nowMode = fitModeOf(nowModel, now.selection.fitMode);

  if (nowMode === undefined) {
    return;
  }
  now.acceptAssumptions(
    nowMode.id,
    assumptionsKey(
      nowMode,
      now.selection.scattering,
      fitAssumptions(now, nowMode),
    ),
  );
  const built = fitRequest(now, models);

  // Bounds narrowed in the review can leave a start outside them, which Run then names.
  if (
    "request" in built &&
    startsOutsideBounds(built.request, now.customBounds[nowMode.id]).length ===
      0
  ) {
    dropGuess();
    void runFit(built.request, nowModel?.fit_modes ?? []);
  }
};

/**
 * A change of data, mode or range makes the running fit one of something no longer on screen.
 * Leaving this screen is no such change, and a fit goes on.
 */
const useStopOnNewInputs = (inputs: string | null): void => {
  const lastInputs = useRef(inputs);
  useEffect(() => {
    if (lastInputs.current !== inputs) {
      lastInputs.current = inputs;

      if (isFitActive(useSessionStore.getState().fit)) {
        stopFit();
      }
    }
  }, [inputs]);
};

const usePreparedFit = (models: Models) => {
  const selection = useSessionStore((state) => state.selection);
  const parameters = useSessionStore((state) => state.parameters);
  const data = useSessionStore((state) => state.data);
  const interpolation = useSessionStore((state) => state.interpolation);
  const customBounds = useSessionStore((state) => state.customBounds);
  const held = useSessionStore((state) => state.held);

  return {
    selection,
    customBounds,
    prepared: useMemo(
      () =>
        fitRequest(
          { selection, parameters, data, interpolation, customBounds, held },
          models,
        ),
      [selection, parameters, data, interpolation, customBounds, held, models],
    ),
  };
};

const outsideBounds = (
  request: Schema<"FitApiRequest"> | null,
  mode: { id: string } | undefined,
  customBounds: SessionState["customBounds"],
): string[] =>
  request === null || mode === undefined
    ? []
    : startsOutsideBounds(request, customBounds[mode.id]);

type FitMode = Schema<"FitModeResponse">;

const reviewState = ({
  mode,
  assumptions,
  scattering,
  accepted,
  reviewing,
}: {
  mode: FitMode | undefined;
  assumptions: FitAssumptions | null;
  scattering: SessionState["selection"]["scattering"];
  accepted: SessionState["acceptedAssumptions"];
  reviewing: boolean;
}) => {
  if (mode === undefined || assumptions === null) {
    return { unreviewed: false, changedSinceAccepted: false, review: null };
  }
  const key = assumptionsKey(mode, scattering, assumptions);
  // A fit runs only on bounds and multiplicities the user accepted as they now stand.
  const unreviewed = accepted[mode.id] !== key;

  return {
    unreviewed,
    changedSinceAccepted: unreviewed && accepted[mode.id] !== undefined,
    review: reviewing ? { mode, assumptions } : null,
  };
};

export const useFitControl = () => {
  const { data: models } = useModels();
  const { selection, customBounds, prepared } = usePreparedFit(models?.models);
  const fit = useSessionStore((state) => state.fit);
  const resetParameters = useSessionStore((state) => state.resetParameters);
  const accepted = useSessionStore((state) => state.acceptedAssumptions);
  const [reviewing, setReviewing] = useState(false);

  const model = models?.models.find(({ id }) => id === selection.model);
  const mode = fitModeOf(model, selection.fitMode);
  const request = "request" in prepared ? prepared.request : null;
  const assumptions = useMemo(
    () =>
      mode === undefined
        ? null
        : fitAssumptions({ selection, customBounds }, mode),
    [mode, selection, customBounds],
  );
  const { unreviewed, changedSinceAccepted, review } = reviewState({
    mode,
    assumptions,
    scattering: selection.scattering,
    accepted,
    reviewing,
  });
  const inputs = request === null ? null : fitInputsKey(request);
  const active = isFitActive(fit);
  const blocker = fitBlocker(
    prepared,
    outsideBounds(request, mode, customBounds),
  );

  useStopOnNewInputs(inputs);

  return {
    fit,
    active,
    iterative: mode?.iterative === true,
    blocker,
    unreviewed,
    changedSinceAccepted,
    review,
    run: () => {
      if (request === null) {
        return;
      }

      if (unreviewed) {
        setReviewing(true);

        return;
      }
      dropGuess();
      void runFit(request, model?.fit_modes ?? []);
    },
    acceptAndRun: () => {
      setReviewing(false);
      acceptNowAndRun(models?.models);
    },
    cancelReview: () => {
      setReviewing(false);
    },
    stop: stopFit,
    reset: () => {
      if (active) {
        stopFit();
      }

      if (mode !== undefined) {
        resetParameters(mode.id, model?.fit_modes ?? []);
      }
    },
  };
};
