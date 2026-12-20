// Only with `?timing`, or they would pile up; scripts/measure-latency.mjs reads them. Durations
// only, never values or data, and they stay in this tab.

export const TIMING_PREFIX = "seeband:";

let enabled =
  typeof location !== "undefined" &&
  new URLSearchParams(location.search).has("timing");

export function setTimingEnabled(on: boolean): void {
  enabled = on;
}

export function timingEnabled(): boolean {
  return enabled && typeof performance !== "undefined";
}

/** Records `name` as lasting from `startMs` to now, both on `performance.now()`'s clock. */
export function measureSince(name: string, startMs: number): void {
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
}
