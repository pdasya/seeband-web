import { useEffect, useRef, useState, useSyncExternalStore } from "react";

import type { CalcResponse } from "@/api/client";
import {
  blendCalc,
  blendValues,
  calcNear,
  FIT_TAIL_MS,
  glideFraction,
  SETTLE_MS,
  type Values,
  valuesNear,
} from "@/model/glide";
import type { LiveCalc, LiveCurves } from "@/model/useLiveCurves";
import { useSessionStore } from "@/session/store";

const FRAME_MS = 33;

const REDUCED_MOTION = "(prefers-reduced-motion: reduce)";

function motionQuery(): MediaQueryList | null {
  return typeof window !== "undefined" &&
    typeof window.matchMedia === "function"
    ? window.matchMedia(REDUCED_MOTION)
    : null;
}

function subscribeMotion(onChange: () => void): () => void {
  const query = motionQuery();
  query?.addEventListener("change", onChange);
  return () => query?.removeEventListener("change", onChange);
}

/** Whether the user asks for reduced motion, following a change of the setting. */
function useReducedMotion(): boolean {
  return useSyncExternalStore(
    subscribeMotion,
    () => motionQuery()?.matches === true,
    () => false,
  );
}

/**
 * Whether values on screen glide: while a fit runs, and with `tail` for a moment after it ends so
 * that they reach its result smoothly. Never with reduced motion. Values the user can edit take no
 * tail: once a fit ends, they show what is stored, so that a key or a drag starts from it.
 */
export function useFitMotion({ tail: withTail }: { tail: boolean }): boolean {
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
}

/**
 * Whether the charts glide from one answer to the next: always, as a slider drag gets an answer only
 * every few hundred milliseconds and a fit one at each iteration, but never with reduced motion.
 */
export function useChartMotion(): boolean {
  return !useReducedMotion();
}

/**
 * `target`, reached by a glide from what was shown while `moving`, and at once otherwise. `mix`
 * returns null where the two cannot blend, and the target then shows at once.
 */
export function useGlide<T>(
  target: T,
  moving: boolean,
  mix: (from: T, to: T, fraction: number) => T | null,
  reached: (shown: T, to: T) => boolean,
): T {
  const [shown, setShown] = useState(target);
  const current = useRef(target);
  // Kept across targets: iterations can come faster than frames, and each must not start the
  // frame clock again, or nothing would move until they stop.
  const lastFrame = useRef<number | null>(null);
  useEffect(() => {
    if (!moving) {
      current.current = target;
      lastFrame.current = null;
      setShown(target);
      return undefined;
    }
    const began = performance.now();
    let frame = requestAnimationFrame(function step(now: number) {
      const last = lastFrame.current ?? now - FRAME_MS;
      // About 30 frames a second: each redraws every chart, which a faster rate would only queue.
      if (now - last < FRAME_MS && now - began < SETTLE_MS) {
        frame = requestAnimationFrame(step);
        return;
      }
      lastFrame.current = now;
      const next = mix(current.current, target, glideFraction(now - last));
      const done =
        next === null || now - began >= SETTLE_MS || reached(next, target);
      current.current = done ? target : next;
      if (done) {
        // A later target, after a rest, starts with a frame of its own length.
        lastFrame.current = null;
      }
      setShown(current.current);
      if (!done) {
        frame = requestAnimationFrame(step);
      }
    });
    return () => {
      cancelAnimationFrame(frame);
    };
  }, [target, moving, mix, reached]);
  return moving ? shown : target;
}

/** Parameter values that glide while `moving`. Pass a stable object for unchanged values. */
export function useGlidingValues(values: Values, moving: boolean): Values {
  return useGlide(values, moving, blendValues, valuesNear);
}

function useGlidingCalc(live: LiveCalc, moving: boolean): LiveCalc {
  const result = useGlide<CalcResponse | null>(
    live.result,
    moving,
    blendCalc,
    calcNear,
  );
  return result === live.result ? live : { ...live, result };
}

/**
 * The curves the charts draw, gliding while `moving`. Only the curves glide: the RMSE and issues
 * are those of the latest answer, and the Result panel takes the answers as they come.
 */
export function useGlidingCurves(
  live: LiveCurves,
  moving: boolean,
): LiveCurves {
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
  return {
    ...live,
    measured,
    derived: {
      chemical_potential: chemical,
      seebeck_by_band: bands,
      electrical_conductivity: electrical,
      thermal_conductivity: thermal,
      lorenz_number: lorenz,
      carrier_concentration_by_band: carriers,
      power_factor: powerFactor,
      hall_mobility: hallMobility,
      weighted_mobility: weightedMobility,
    },
  };
}
