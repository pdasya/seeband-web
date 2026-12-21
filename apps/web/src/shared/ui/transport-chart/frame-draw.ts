import { rethrowLater } from "../../lib/rethrow-later";

/** One frame at 60 Hz. */
export const FRAME_MS = 1000 / 60;

export interface FrameDraw {
  /** Draws once in a coming frame; a newer drawing asked for before then replaces this one. */
  request: (draw: () => void) => void;
  cancel: () => void;
}

export interface DrawLoop {
  /** One chart's drawings. */
  chart: () => FrameDraw;
}

/**
 * Every chart draws at most once a frame, however often its input changes, and the charts draw
 * together while they fit in a frame. When drawing takes longer than a frame, as on a slow
 * machine, the charts left wait for the next frame, and as long again is left to the browser, so
 * that input and painting keep up: the charts then show fewer of a glide's frames, not later ones.
 */
export const createDrawLoop = (): DrawLoop => {
  const state = {
    draws: new Map<symbol, () => void>(),
    frame: null as number | null,
    restUntilMs: 0,
  };
  const run = () => {
    state.frame = null;

    if (performance.now() < state.restUntilMs) {
      state.frame = requestAnimationFrame(run);

      return;
    }
    const startedAtMs = performance.now();
    // In the order asked, as a newer drawing keeps its chart's place: each chart has its turn.
    for (const [key, draw] of state.draws) {
      state.draws.delete(key);
      // One failing chart must not stop the others, nor the next frame.
      try {
        draw();
      } catch (error) {
        rethrowLater(error);
      }

      if (performance.now() - startedAtMs > FRAME_MS) {
        break;
      }
    }
    const endedAtMs = performance.now();
    const tookMs = endedAtMs - startedAtMs;
    state.restUntilMs = tookMs > FRAME_MS ? endedAtMs + tookMs : 0;

    if (state.draws.size > 0) {
      state.frame ??= requestAnimationFrame(run);
    }
  };

  return {
    chart: () => {
      const key = Symbol("chart");

      return {
        request: (draw) => {
          state.draws.set(key, draw);
          state.frame ??= requestAnimationFrame(run);
        },
        cancel: () => {
          state.draws.delete(key);

          if (state.draws.size === 0 && state.frame !== null) {
            cancelAnimationFrame(state.frame);
            state.frame = null;
          }
        },
      };
    },
  };
};

const charts = createDrawLoop();

export const createFrameDraw = (): FrameDraw => charts.chart();
