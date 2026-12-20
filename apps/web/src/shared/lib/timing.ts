// Only with `?timing`, or they would pile up; scripts/measure-latency.mjs reads them. Durations
// only, never values or data, and they stay in this tab.

const TIMING_PREFIX = "seeband:";

let enabled =
  typeof location !== "undefined" &&
  new URLSearchParams(location.search).has("timing");

export const setTimingEnabled = (on: boolean): void => {
  enabled = on;
};

const timingEnabled = (): boolean =>
  enabled && typeof performance !== "undefined";

/** Records `name` as lasting from `startMs` to now, both on `performance.now()`'s clock. */
export const measureSince = (name: string, startMs: number): void => {
  if (!timingEnabled()) {
    return;
  }
  try {
    performance.measure(`${TIMING_PREFIX}${name}`, {
      start: startMs,
      end: performance.now(),
    });
  } catch {
    // A browser without User Timing Level 3 options only loses the measurement.
  }
};
