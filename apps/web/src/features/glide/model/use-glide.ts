import {
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";

import {
  type LiveCalc,
  type LiveCurves,
  type SessionState,
  useSessionStore,
} from "@entities/session";
import type { Schema } from "@shared/api";

import {
  blendCalc,
  blendValues,
  calcNear,
  FIT_TAIL_MS,
  glideFraction,
  SETTLE_MS,
  type Values,
  valuesNear,
} from "../api/glide";
import { createFrameClock } from "../lib/frame-clock";

// About 30 frames a second: each redraws every chart, which a faster rate would only queue.
const FRAME_MS = 33;
const clock = createFrameClock(FRAME_MS);

const REDUCED_MOTION = "(prefers-reduced-motion: reduce)";

// Made once, not on each render; again only if `matchMedia` itself is replaced, as by a test.
const motion: {
  matchMedia: Window["matchMedia"] | null;
  query: MediaQueryList | null;
} = { matchMedia: null, query: null };

const motionQuery = (): MediaQueryList | null => {
  if (
    typeof window === "undefined" ||
    typeof window.matchMedia !== "function"
  ) {
    return null;
  }

  if (motion.matchMedia !== window.matchMedia) {
    motion.matchMedia = window.matchMedia;
    motion.query = window.matchMedia(REDUCED_MOTION);
  }

  return motion.query;
};

const subscribeMotion = (onChange: () => void): (() => void) => {
  const query = motionQuery();
  query?.addEventListener("change", onChange);

  return () => query?.removeEventListener("change", onChange);
};

const useReducedMotion = (): boolean =>
  useSyncExternalStore(
    subscribeMotion,
    () => motionQuery()?.matches === true,
    () => false,
  );

/**
 * Never with reduced motion. Editable values take no tail, so a key or drag starts from what is
 * stored.
 */
export const useFitMotion = ({
  tail: withTail,
}: {
  tail: boolean;
}): boolean => {
  const reduced = useReducedMotion();
  const running = useSessionStore((state) => state.fit.status === "running");
  const [wasRunning, setWasRunning] = useState(running);
  const [tail, setTail] = useState(false);

  if (running !== wasRunning) {
    setWasRunning(running);
    setTail(!running);
  }
  useEffect(() => {
    if (!tail) {
      return undefined;
    }
    const timer = setTimeout(() => {
      setTail(false);
    }, FIT_TAIL_MS);

    return () => {
      clearTimeout(timer);
    };
  }, [tail]);

  return (running || (withTail && tail)) && !reduced;
};

/**
 * Plotly draws every point again in each frame of a glide. With 2000 measured points of a quantity
 * a frame took up to 50 ms, and 210 ms at four times slower CPU, where the page then spent most of
 * a drag in long tasks. Past this many points of one quantity, each answer is drawn once.
 */
export const MAX_GLIDE_POINTS = 500;

const mostPoints = (state: SessionState): number =>
  Math.max(
    0,
    ...Object.values(state.data).map(
      (entry) => entry?.measurement.temperature_k.length ?? 0,
    ),
    ...Object.values(state.interpolation.values).map(
      (values) => values?.temperature_k.length ?? 0,
    ),
  );

/**
 * But with reduced motion or many points, as answers come only every few hundred ms or per
 * iteration.
 */
export const useChartMotion = (): boolean => {
  const reduced = useReducedMotion();
  const dense = useSessionStore(
    (state) => mostPoints(state) > MAX_GLIDE_POINTS,
  );

  return !reduced && !dense;
};

const useGlide = <T>(
  target: T,
  moving: boolean,
  mix: (from: T, to: T, fraction: number) => T | null,
  reached: (shown: T, to: T) => boolean,
): T => {
  const [shown, setShown] = useState(target);

  // At rest, what is shown follows the target, for a glide to start from.
  if (!moving && shown !== target) {
    setShown(target);
  }
  const current = useRef(target);
  // Kept across targets: iterations can come faster than frames, and each must not start the
  // frame clock again, or nothing would move until they stop.
  const lastFrame = useRef<number | null>(null);
  useEffect(() => {
    if (!moving) {
      current.current = target;
      lastFrame.current = null;

      return undefined;
    }
    const began = performance.now();
    const stop = clock.subscribe((now) => {
      const last = lastFrame.current ?? now - FRAME_MS;
      lastFrame.current = now;
      const next = mix(current.current, target, glideFraction(now - last));
      const done =
        next === null || now - began >= SETTLE_MS || reached(next, target);
      current.current = done ? target : next;

      if (done) {
        // A later target, after a rest, starts with a frame of its own length.
        lastFrame.current = null;
        stop();
      }
      setShown(current.current);
    });

    return stop;
  }, [target, moving, mix, reached]);

  return moving ? shown : target;
};

/** Parameter values that glide while `moving`. Pass a stable object for unchanged values. */
export const useGlidingValues = (values: Values, moving: boolean): Values =>
  useGlide(values, moving, blendValues, valuesNear);

/**
 * Whether this answer follows a curve shown as outdated: it then comes at once, as a glide would
 * draw the curves between the two as if they were current. A fit's iterations always glide.
 */
const useReplacesOutdated = (live: LiveCalc, fitting: boolean): boolean => {
  const [seen, setSeen] = useState({
    result: live.result,
    outdated: false,
    replaces: false,
  });
  const outdated = live.outdated === true && !fitting;

  if (seen.result !== live.result) {
    const next = { result: live.result, outdated, replaces: seen.outdated };
    setSeen(next);

    return next.replaces;
  }

  if (seen.outdated !== outdated) {
    setSeen({ ...seen, outdated });
  }

  return seen.replaces;
};

const useGlidingCalc = (
  live: LiveCalc,
  { moving, fitting }: ChartMotion,
): LiveCalc => {
  const replaces = useReplacesOutdated(live, fitting);
  const result = useGlide<Schema<"CalcResponse"> | null>(
    live.result,
    moving && !replaces,
    blendCalc,
    calcNear,
  );

  return useMemo(
    () => (result === live.result ? live : { ...live, result, behind: true }),
    [live, result],
  );
};

interface ChartMotion {
  moving: boolean;
  fitting: boolean;
}

/** Only the curves glide; the RMSE and issues are those of the latest answer. */
export const useGlidingCurves = (
  live: LiveCurves,
  moves: boolean,
): LiveCurves => {
  const fitting = useSessionStore((state) => state.fit.status === "running");
  const moving = { moving: moves, fitting };
  const measured = useGlidingCalc(live.measured, moving);
  const { derived } = live;
  const chemical = useGlidingCalc(derived.chemical_potential, moving);
  const bands = useGlidingCalc(derived.seebeck_by_band, moving);
  const electrical = useGlidingCalc(derived.electrical_conductivity, moving);
  const thermal = useGlidingCalc(derived.thermal_conductivity, moving);
  const lorenz = useGlidingCalc(derived.lorenz_number, moving);
  const carriers = useGlidingCalc(
    derived.carrier_concentration_by_band,
    moving,
  );
  const powerFactor = useGlidingCalc(derived.power_factor, moving);
  const hallMobility = useGlidingCalc(derived.hall_mobility, moving);
  const weightedMobility = useGlidingCalc(derived.weighted_mobility, moving);
  const glidingDerived = useMemo(
    () => ({
      chemical_potential: chemical,
      seebeck_by_band: bands,
      electrical_conductivity: electrical,
      thermal_conductivity: thermal,
      lorenz_number: lorenz,
      carrier_concentration_by_band: carriers,
      power_factor: powerFactor,
      hall_mobility: hallMobility,
      weighted_mobility: weightedMobility,
    }),
    [
      chemical,
      bands,
      electrical,
      thermal,
      lorenz,
      carriers,
      powerFactor,
      hallMobility,
      weightedMobility,
    ],
  );

  return useMemo(
    () => ({ ...live, measured, derived: glidingDerived }),
    [live, measured, glidingDerived],
  );
};
