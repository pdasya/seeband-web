import { rethrowLater } from "@shared/lib/rethrow-later";

export type Tick = (now: number) => void;

export interface FrameClock {
  /** Calls `tick` on each of the clock's frames until the returned function is called. */
  subscribe: (tick: Tick) => () => void;
}

/**
 * One animation-frame loop for every glide, ticking at most once each `frameMs`. All glides then
 * step in the same frame, and React draws their states in one commit instead of one each.
 */
export const createFrameClock = (frameMs: number): FrameClock => {
  const state = {
    ticks: new Set<Tick>(),
    frame: null as number | null,
    lastTick: null as number | null,
  };
  const step = (now: number) => {
    state.frame = null;
    const { lastTick } = state;
    // A clock that went back, as a test's fake one, ticks at once rather than waiting for it.
    const early =
      lastTick !== null && now >= lastTick && now - lastTick < frameMs;

    if (!early) {
      state.lastTick = now;
      // One failing glide must not stop the others, nor the next frame.
      for (const tick of [...state.ticks]) {
        try {
          tick(now);
        } catch (error) {
          rethrowLater(error);
        }
      }
    }

    // A tick may have ended the last glide, or started one that asked for this frame already.
    if (state.frame === null && state.ticks.size > 0) {
      state.frame = requestAnimationFrame(step);
    }
  };

  return {
    subscribe: (tick) => {
      state.ticks.add(tick);
      state.frame ??= requestAnimationFrame(step);

      return () => {
        state.ticks.delete(tick);

        if (state.ticks.size === 0 && state.frame !== null) {
          cancelAnimationFrame(state.frame);
          state.frame = null;
        }
      };
    },
  };
};
