import { useSessionStore } from "@entities/session";
import {
  apiClient,
  ApiError,
  type FitEvent,
  NETWORK_ERROR,
  type Schema,
  streamFit,
} from "@shared/api";
import { createFrameBatch, type FrameBatch } from "@shared/lib/frame-batch";

// Here rather than in a component, so that a fit goes on while another screen is open.
let controller: AbortController | null = null;
let currentRun = 0;
let currentEvents: FrameBatch<FitEvent> | null = null;

const store = () => useSessionStore.getState();

const failureOf = (error: unknown) => {
  const failure =
    error instanceof ApiError
      ? error
      : new ApiError(0, NETWORK_ERROR, "The request failed");

  return {
    code: failure.code,
    message: failure.message,
    details: failure.details,
  };
};

export const stopFit = (): void => {
  controller?.abort();
  controller = null;
  // Events that came before the Stop still count, and before it.
  currentEvents?.flush();
  store().fitStopped(currentRun);
};

/** `modes`: those of the fit's model, which its values reach where they take them. */
export const runFit = async (
  request: Schema<"FitApiRequest">,
  modes: readonly Schema<"FitModeResponse">[],
): Promise<void> => {
  controller?.abort();
  currentEvents?.flush();
  const own = new AbortController();
  controller = own;
  const run = store().fitRequested({
    fitMode: request.fit_mode,
    modes,
    start: request.start,
  });
  currentRun = run;
  // Events that come in one frame render once, together. An event that fails to apply ends the fit
  // as a failure, as it did when events were applied in the stream loop, so it cannot hang running.
  const events = createFrameBatch<FitEvent>((batch) => {
    for (const event of batch) {
      try {
        store().fitEvent(run, event);
      } catch (error) {
        own.abort();
        store().fitFailed(run, failureOf(error));

        return;
      }
    }
  });
  currentEvents = events;
  try {
    for await (const event of streamFit(apiClient, request, own.signal)) {
      events.push(event);
    }
    events.flush();
  } catch (error) {
    events.flush();
    // After a Stop, a newer run or a failed event, the store no longer takes this one's failure.
    store().fitFailed(run, failureOf(error));
  } finally {
    if (controller === own) {
      controller = null;
    }

    if (currentEvents === events) {
      currentEvents = null;
    }
  }
};
