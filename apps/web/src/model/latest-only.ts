import { ApiError, NETWORK_ERROR } from "@api/errors";
import { measureSince } from "@model/timing";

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
export function retriesByItself(error: ApiError): boolean {
  return (
    (error.status === 429 || error.status === 503) &&
    error.retryAfterS !== null &&
    error.retryAfterS <= MAX_RETRY_AFTER_S
  );
}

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

/**
 * One request at a time, always the latest values, so requests cannot pile up on a slower server.
 * The server cannot stop a started calculation, so a change does not abort it, and an old answer
 * never arrives after a newer one.
 */
export class LatestOnly<Result> {
  private latest: string | null = null;
  private waiting = false;
  private sent: string | null = null;
  private running: AbortController | null = null;
  private run = 0;
  private firstChangeAtMs: number | null = null;
  private lastChangeAtMs = 0;
  private notBeforeMs = 0;
  private debounceTimer: ReturnType<typeof setTimeout> | null = null;
  private retryTimer: ReturnType<typeof setTimeout> | null = null;
  private stuckTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(private readonly handlers: LatestOnlyHandlers<Result>) {}

  /** `waiting` holds requests back while their data are on their way; null ends what is running. */
  change(body: string | null, waiting: boolean): void {
    if (body === this.latest && waiting === this.waiting) {
      return;
    }

    if (body !== this.latest) {
      this.lastChangeAtMs = performance.now();
    }
    this.latest = body;
    this.waiting = waiting;

    if (body === null) {
      this.stop();
    } else if (waiting) {
      this.clearDebounce();
    } else {
      this.debounce();
    }
  }

  dispose(): void {
    this.stop();
    this.latest = null;
    this.waiting = false;
  }

  private stop(): void {
    this.run += 1;
    this.running?.abort();
    this.running = null;
    this.sent = null;
    this.notBeforeMs = 0;
    this.clearDebounce();
    this.clearTimer("retryTimer");
    this.clearTimer("stuckTimer");
  }

  private clearTimer(name: "retryTimer" | "stuckTimer" | "debounceTimer") {
    const timer = this[name];

    if (timer !== null) {
      clearTimeout(timer);
      this[name] = null;
    }
  }

  private clearDebounce(): void {
    this.clearTimer("debounceTimer");
    this.firstChangeAtMs = null;
  }

  private debounce(): void {
    const now = Date.now();
    this.firstChangeAtMs ??= now;
    this.clearTimer("debounceTimer");
    this.debounceTimer = setTimeout(
      () => {
        this.debounceTimer = null;
        this.firstChangeAtMs = null;
        this.sendLatest();
      },
      Math.min(
        DEBOUNCE_MS,
        Math.max(0, MAX_WAIT_MS - (now - this.firstChangeAtMs)),
      ),
    );
  }

  private sendLatest(): void {
    const body = this.latest;

    if (
      body === null ||
      body === this.sent ||
      this.running !== null ||
      this.waiting ||
      Date.now() < this.notBeforeMs
    ) {
      return;
    }
    this.sent = body;
    this.run += 1;
    const { run } = this;
    const controller = new AbortController();
    this.running = controller;
    const sentAtMs = performance.now();
    this.stuckTimer = setTimeout(() => {
      this.run += 1;
      controller.abort();
      this.timeFailure(sentAtMs);
      this.failed(
        new ApiError(504, "calculation_timeout", "No answer in time"),
        body,
      );
    }, STUCK_AFTER_MS);

    this.handlers
      .send(body, controller.signal)
      .then((result) => {
        if (run === this.run) {
          const changedAtMs = body === this.latest ? this.lastChangeAtMs : null;
          this.timeAnswer(sentAtMs, changedAtMs);
          this.finish();
          this.handlers.onResult(result, body, changedAtMs);
          this.next();
        }
      })
      .catch((error: unknown) => {
        if (run === this.run) {
          this.timeFailure(sentAtMs);
          this.failed(
            error instanceof ApiError
              ? error
              : new ApiError(0, NETWORK_ERROR, "The request failed"),
            body,
          );
        }
      });
  }

  private timeAnswer(sentAtMs: number, changedAtMs: number | null): void {
    const { timing } = this.handlers;

    if (timing === undefined) {
      return;
    }
    measureSince(`${timing}:request`, sentAtMs);

    if (changedAtMs !== null) {
      measureSince(`${timing}:change-to-answer`, changedAtMs);
    }
  }

  private timeFailure(sentAtMs: number): void {
    if (this.handlers.timing !== undefined) {
      measureSince(`${this.handlers.timing}:failed`, sentAtMs);
    }
  }

  private finish(): void {
    this.running = null;
    this.clearTimer("stuckTimer");
  }

  private failed(error: ApiError, body: string): void {
    this.finish();

    if (retriesByItself(error)) {
      const delayMs = (error.retryAfterS ?? 0) * 1000;
      this.sent = null;
      this.notBeforeMs = Date.now() + delayMs;
      this.clearTimer("retryTimer");
      this.retryTimer = setTimeout(() => {
        this.retryTimer = null;
        this.sendLatest();
      }, delayMs);
      this.handlers.onFailure(error, null, body);
    } else {
      this.handlers.onFailure(error, body, body);
      this.next();
    }
  }

  // Values that changed during a request go now, unless a debounce is still waiting for them.
  private next(): void {
    if (this.debounceTimer === null) {
      this.sendLatest();
    }
  }
}
