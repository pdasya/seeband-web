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

export const stopFit = (): void => {
  controller?.abort();
  controller = null;
  // Events that came before the Stop still count, and before it.
  currentEvents?.flush();
  store().fitStopped(currentRun);
};

export const runFit = async (
  request: Schema<"FitApiRequest">,
): Promise<void> => {
  controller?.abort();
  currentEvents?.flush();
  const own = new AbortController();
  controller = own;
  const run = store().fitRequested(request.fit_mode, request.start);
  currentRun = run;
  // Events that come in one frame render once, together.
  const events = createFrameBatch<FitEvent>((batch) => {
    for (const event of batch) {
      store().fitEvent(run, event);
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
    // After a Stop or a newer run, the store no longer takes this one's failure.
    const failure =
      error instanceof ApiError
        ? error
        : new ApiError(0, NETWORK_ERROR, "The request failed");
    store().fitFailed(run, {
      code: failure.code,
      message: failure.message,
      details: failure.details,
    });
  } finally {
    if (controller === own) {
      controller = null;
    }

    if (currentEvents === events) {
      currentEvents = null;
    }
  }
};
