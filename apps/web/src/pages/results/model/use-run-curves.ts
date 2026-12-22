import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import { fitModeOf } from "@entities/fit-model";
import { calcRequest, type FitRun } from "@entities/session";
import { apiClient, type Schema, unwrap } from "@shared/api";

type Models = readonly Schema<"ModelResponse">[] | undefined;

/** Its end time and number, as numbering starts again with a restored session. */
export const runKey = (run: FitRun): string =>
  `${run.finishedAt}#${String(run.number)}`;

export const modeOf = (run: FitRun, models: Models) =>
  fitModeOf(
    models?.find(({ id }) => id === run.selection.model),
    run.selection.fitMode,
  );

const requestOf = (
  run: FitRun | undefined,
  models: Models,
): Schema<"CalcRequest"> | null => {
  const mode = run === undefined ? undefined : modeOf(run, models);

  return run === undefined || mode === undefined
    ? null
    : calcRequest(
        {
          selection: run.selection,
          parameters: { [mode.id]: run.parameters },
          data: run.data,
          interpolation: run.interpolation,
        },
        models,
      );
};

/**
 * Asked once: a run never changes, so neither does its answer. With the shared rule for retries,
 * which leaves a 429 to its own Retry-After rather than repeating it at once.
 */
const useRunCurve = (
  request: Schema<"CalcRequest"> | null,
  run: FitRun | undefined,
  enabled: boolean,
) =>
  useQuery({
    queryKey: ["run-curve", run === undefined ? null : runKey(run)],
    queryFn: () =>
      request === null
        ? Promise.resolve(null)
        : unwrap(apiClient.POST("/api/calc", { body: request })),
    enabled: enabled && request !== null,
    staleTime: Number.POSITIVE_INFINITY,
  });

/**
 * The curves of two runs for their own points. The second is asked once the first has its answer:
 * Results already asks for its measured curves, its derived curves and a sweep, and a client may
 * have four calculations at once, so a fifth would be refused.
 */
export const useRunCurves = (
  a: FitRun | undefined,
  b: FitRun | undefined,
  models: Models,
) => {
  const requestA = useMemo(() => requestOf(a, models), [a, models]);
  const requestB = useMemo(() => requestOf(b, models), [b, models]);
  const curveA = useRunCurve(requestA, a, true);
  const curveB = useRunCurve(
    requestB,
    b,
    requestA === null || !curveA.isPending,
  );
  const samePoints = useMemo(
    () =>
      requestA !== null &&
      requestB !== null &&
      JSON.stringify(requestA.measurements) ===
        JSON.stringify(requestB.measurements),
    [requestA, requestB],
  );

  return { requestA, requestB, curveA, curveB, samePoints };
};
