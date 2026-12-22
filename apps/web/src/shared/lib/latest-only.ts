import { ApiError, NETWORK_ERROR } from "../api/errors";
import { measureSince } from "./timing";

// Until the values rest, or at the latest at the longer delay, so that a curve follows a long drag.
// The charts glide between the answers, so a drag stays smooth at about three answers a second,
// well within the server's limit of 10 calculations a second for a client.
export const DEBOUNCE_MS = 250;
export const MAX_WAIT_MS = 300;
// Past the API's own limit on a calculation. With one request at a time, a stuck one would block
// every later change.
export const STUCK_AFTER_MS = 60_000;
// If a limit asks for longer, the next change tries again anyway.
const MAX_RETRY_AFTER_S = 30;

/** A 429 (rate or calculations) or a 503 (busy) that says when to try again. */
export const retriesByItself = (error: ApiError): boolean =>
  (error.status === 429 || error.status === 503) &&
  error.retryAfterS !== null &&
  error.retryAfterS <= MAX_RETRY_AFTER_S;

export interface LatestOnlyHandlers<Result> {
  send: (body: string, signal: AbortSignal) => Promise<Result>;
  /** On `performance.now()`'s clock while the values are the latest, else null. */
  onResult: (result: Result, body: string, changedAtMs: number | null) => void;
  onFailure: (error: ApiError, settled: string | null, sent: string) => void;
  /**
   * Names User Timing entries for each request: `<timing>:request`, from sending to the answer;
   * `<timing>:failed`, from sending to a failure; and `<timing>:change-to-answer`, from the last
   * change of the values to the answer for them, which includes the debounce and any wait for an
   * earlier request. A change of `waiting` alone is not a change of the values.
   */
  timing?: string;
}

type Timer = ReturnType<typeof setTimeout>;

interface LatestOnlyState<Result> {
  handlers: LatestOnlyHandlers<Result>;
  latest: string | null;
  waiting: boolean;
  sent: string | null;
  running: AbortController | null;
  run: number;
  firstChangeAtMs: number | null;
  lastChangeAtMs: number;
  notBeforeMs: number;
  debounceTimer: Timer | null;
  retryTimer: Timer | null;
  stuckTimer: Timer | null;
}

type TimerName = "retryTimer" | "stuckTimer" | "debounceTimer";

const clearTimer = <Result>(
  state: LatestOnlyState<Result>,
  name: TimerName,
) => {
  const timer = state[name];

  if (timer !== null) {
    clearTimeout(timer);
    state[name] = null;
  }
};

const clearDebounce = <Result>(state: LatestOnlyState<Result>): void => {
  clearTimer(state, "debounceTimer");
  state.firstChangeAtMs = null;
};

const stop = <Result>(state: LatestOnlyState<Result>): void => {
  state.run += 1;
  state.running?.abort();
  state.running = null;
  state.sent = null;
  state.notBeforeMs = 0;
  clearDebounce(state);
  clearTimer(state, "retryTimer");
  clearTimer(state, "stuckTimer");
};

const timeAnswer = <Result>(
  state: LatestOnlyState<Result>,
  sentAtMs: number,
  changedAtMs: number | null,
): void => {
  const { timing } = state.handlers;

  if (timing === undefined) {
    return;
  }
  measureSince(`${timing}:request`, sentAtMs);

  if (changedAtMs !== null) {
    measureSince(`${timing}:change-to-answer`, changedAtMs);
  }
};

const timeFailure = <Result>(
  state: LatestOnlyState<Result>,
  sentAtMs: number,
): void => {
  if (state.handlers.timing !== undefined) {
    measureSince(`${state.handlers.timing}:failed`, sentAtMs);
  }
};

const finish = <Result>(state: LatestOnlyState<Result>): void => {
  state.running = null;
  clearTimer(state, "stuckTimer");
};

// Values that changed during a request go now, unless a debounce is still waiting for them.
const next = <Result>(state: LatestOnlyState<Result>): void => {
  if (state.debounceTimer === null) {
    sendLatest(state);
  }
};

const failed = <Result>(
  state: LatestOnlyState<Result>,
  error: ApiError,
  body: string,
): void => {
  finish(state);

  if (retriesByItself(error)) {
    const delayMs = (error.retryAfterS ?? 0) * 1000;
    state.sent = null;
    state.notBeforeMs = Date.now() + delayMs;
    clearTimer(state, "retryTimer");
    state.retryTimer = setTimeout(() => {
      state.retryTimer = null;
      sendLatest(state);
    }, delayMs);
    state.handlers.onFailure(error, null, body);
  } else {
    state.handlers.onFailure(error, body, body);
    next(state);
  }
};

const canSend = <Result>(
  state: LatestOnlyState<Result>,
  body: string | null,
): body is string =>
  body !== null &&
  body !== state.sent &&
  state.running === null &&
  !state.waiting &&
  Date.now() >= state.notBeforeMs;

const sendLatest = <Result>(state: LatestOnlyState<Result>): void => {
  const body = state.latest;

  if (!canSend(state, body)) {
    return;
  }
  state.sent = body;
  state.run += 1;
  const { run } = state;
  const controller = new AbortController();
  state.running = controller;
  const sentAtMs = performance.now();
  state.stuckTimer = setTimeout(() => {
    state.run += 1;
    controller.abort();
    timeFailure(state, sentAtMs);
    failed(
      state,
      new ApiError(504, "calculation_timeout", "No answer in time"),
      body,
    );
  }, STUCK_AFTER_MS);

  state.handlers
    .send(body, controller.signal)
    .then((result) => {
      if (run === state.run) {
        const changedAtMs = body === state.latest ? state.lastChangeAtMs : null;
        timeAnswer(state, sentAtMs, changedAtMs);
        finish(state);
        state.handlers.onResult(result, body, changedAtMs);
        next(state);
      }
    })
    .catch((error: unknown) => {
      if (run === state.run) {
        timeFailure(state, sentAtMs);
        failed(
          state,
          error instanceof ApiError
            ? error
            : new ApiError(0, NETWORK_ERROR, "The request failed"),
          body,
        );
      }
    });
};

const debounce = <Result>(state: LatestOnlyState<Result>): void => {
  const now = Date.now();
  state.firstChangeAtMs ??= now;
  clearTimer(state, "debounceTimer");
  state.debounceTimer = setTimeout(
    () => {
      state.debounceTimer = null;
      state.firstChangeAtMs = null;
      sendLatest(state);
    },
    Math.min(
      DEBOUNCE_MS,
      Math.max(0, MAX_WAIT_MS - (now - state.firstChangeAtMs)),
    ),
  );
};

export interface LatestOnly {
  /** `waiting` holds requests back while their data are on their way; null ends what is running. */
  change: (body: string | null, waiting: boolean) => void;
  dispose: () => void;
}

/**
 * One request at a time, always the latest values, so requests cannot pile up on a slower server.
 * The server cannot stop a started calculation, so a change does not abort it, and an old answer
 * never arrives after a newer one.
 */
export const createLatestOnly = <Result>(
  handlers: LatestOnlyHandlers<Result>,
): LatestOnly => {
  const state: LatestOnlyState<Result> = {
    handlers,
    latest: null,
    waiting: false,
    sent: null,
    running: null,
    run: 0,
    firstChangeAtMs: null,
    lastChangeAtMs: 0,
    notBeforeMs: 0,
    debounceTimer: null,
    retryTimer: null,
    stuckTimer: null,
  };

  return {
    change: (body, waiting) => {
      if (body === state.latest && waiting === state.waiting) {
        return;
      }

      if (body !== state.latest) {
        state.lastChangeAtMs = performance.now();
      }
      state.latest = body;
      state.waiting = waiting;

      if (body === null) {
        stop(state);
      } else if (waiting) {
        clearDebounce(state);
      } else {
        debounce(state);
      }
    },
    dispose: () => {
      stop(state);
      state.latest = null;
      state.waiting = false;
    },
  };
};
