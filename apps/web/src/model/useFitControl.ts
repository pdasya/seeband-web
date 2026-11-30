import { useEffect, useMemo, useRef, useState } from "react";

import { useModels } from "@/api/queries";
import {
  fitInputsKey,
  fitRequest,
  startsOutsideBounds,
  type FitBlocker,
} from "@/model/fitRequest";
import { runFit, stopFit } from "@/model/fitRun";
import { assumptionsKey, fitAssumptions } from "@/model/fitAssumptions";
import { dropGuess } from "@/model/guessRun";
import { fitModeOf } from "@/model/selection";
import { isFitActive, useSessionStore } from "@/session/store";

/** Run, Stop and Reset for the fit screen, and what they depend on. */
export function useFitControl() {
  const { data: models } = useModels();
  const selection = useSessionStore((state) => state.selection);
  const parameters = useSessionStore((state) => state.parameters);
  const data = useSessionStore((state) => state.data);
  const interpolation = useSessionStore((state) => state.interpolation);
  const customBounds = useSessionStore((state) => state.customBounds);
  const held = useSessionStore((state) => state.held);
  const fit = useSessionStore((state) => state.fit);
  const resetParameters = useSessionStore((state) => state.resetParameters);
  const accepted = useSessionStore((state) => state.acceptedAssumptions);
  const [reviewing, setReviewing] = useState(false);

  const mode = fitModeOf(
    models?.models.find(({ id }) => id === selection.model),
    selection.fitMode,
  );
  const prepared = useMemo(
    () =>
      fitRequest(
        { selection, parameters, data, interpolation, customBounds, held },
        models?.models,
      ),
    [selection, parameters, data, interpolation, customBounds, held, models],
  );
  const request = "request" in prepared ? prepared.request : null;
  const assumptions = useMemo(
    () =>
      mode === undefined
        ? null
        : fitAssumptions({ selection, customBounds }, mode),
    [mode, selection, customBounds],
  );
  const key =
    mode === undefined || assumptions === null
      ? null
      : assumptionsKey(mode, selection.scattering, assumptions);
  // A fit runs only on bounds and multiplicities the user accepted as they now stand (#260).
  const unreviewed =
    mode !== undefined && key !== null && accepted[mode.id] !== key;
  const inputs = request === null ? null : fitInputsKey(request);
  const active = isFitActive(fit);
  const outside =
    request === null || mode === undefined
      ? []
      : startsOutsideBounds(request, customBounds[mode.id]);
  const blocker: FitBlocker | null =
    "blocked" in prepared
      ? prepared.blocked
      : outside.length > 0
        ? { reason: "start_outside_bounds", parameters: outside }
        : null;

  // A change of data, mode or range makes the running fit one of something no longer on screen.
  // Leaving this screen is no such change, and a fit goes on.
  const lastInputs = useRef(inputs);
  useEffect(() => {
    if (lastInputs.current !== inputs) {
      lastInputs.current = inputs;
      if (isFitActive(useSessionStore.getState().fit)) {
        stopFit();
      }
    }
  }, [inputs]);

  return {
    fit,
    active,
    iterative: mode?.iterative === true,
    threshold: mode?.threshold ?? null,
    blocker,
    /** Whether Run asks first to review the bounds and multiplicities, as they are unaccepted. */
    unreviewed,
    /** Whether they were accepted before, and have changed since. */
    changedSinceAccepted:
      unreviewed && mode !== undefined && accepted[mode.id] !== undefined,
    review:
      reviewing && mode !== undefined && assumptions !== null
        ? { mode, assumptions }
        : null,
    run: () => {
      if (request === null) {
        return;
      }
      if (unreviewed) {
        setReviewing(true);
        return;
      }
      dropGuess();
      void runFit(request);
    },
    /** Accepts what the review shows, as it stands now, and runs the fit on it. */
    acceptAndRun: () => {
      setReviewing(false);
      // From the store as it is now, so that a bound committed as focus left it counts.
      const now = useSessionStore.getState();
      const nowMode = fitModeOf(
        models?.models.find(({ id }) => id === now.selection.model),
        now.selection.fitMode,
      );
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
      const built = fitRequest(now, models?.models);
      // Bounds narrowed in the review can leave a start outside them, which Run then names.
      if (
        "request" in built &&
        startsOutsideBounds(built.request, now.customBounds[nowMode.id])
          .length === 0
      ) {
        dropGuess();
        void runFit(built.request);
      }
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
        resetParameters(mode.id);
      }
    },
  };
}
