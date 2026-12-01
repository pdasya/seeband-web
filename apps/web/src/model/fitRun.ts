import type { components } from "@seeband/api-client";

import { apiClient, type FitRequest } from "@/api/client";
import { ApiError, NETWORK_ERROR } from "@/api/errors";
import { streamFit } from "@/api/fitStream";
import { useSessionStore } from "@/session/store";

// Here rather than in a component, so that a fit goes on while another screen is open.
let controller: AbortController | null = null;
let currentRun = 0;
// The request each result of this tab came from, exactly as sent, for checks that refit it.
const sentRequests = new WeakMap<
  components["schemas"]["FitResponse"],
  FitRequest
>();

/** The request a result of a fit run in this tab came from, or undefined. */
export function sentRequestOf(
  result: components["schemas"]["FitResponse"],
): FitRequest | undefined {
  return sentRequests.get(result);
}

function store() {
  return useSessionStore.getState();
}

/** Ends a running fit. The values of its last iteration stay. */
export function stopFit(): void {
  controller?.abort();
  controller = null;
  store().fitStopped(currentRun);
}

/** Runs a fit, and any other that was running ends. It ends in the store's fit state. */
export async function runFit(request: FitRequest): Promise<void> {
  controller?.abort();
  const own = new AbortController();
  controller = own;
  const run = store().fitRequested(
    request.fit_mode,
    request.start,
    request.algorithm ?? "verified-sequential-v2",
  );
  currentRun = run;
  try {
    for await (const event of streamFit(apiClient, request, own.signal)) {
      if (event.type === "done") {
        sentRequests.set(event.result, request);
      }
      store().fitEvent(run, event);
    }
  } catch (error) {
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
  }
}
