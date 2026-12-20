import { SESSION_STRINGS, useLiveCurves } from "@entities/session";
import { useFitControl, useGuess } from "@features/fit";
import { useChartMotion, useGlidingCurves } from "@features/glide";
import { SHARED_STRINGS } from "@shared/config";
import { ChartGrid } from "@widgets/chart-grid";
import { DataBar } from "@widgets/data-bar";
import { FitPanel } from "@widgets/fit-panel";
import { ModelPanel } from "@widgets/model-panel";
import { ParametersPanel } from "@widgets/parameters-panel";
import { ResultPanel } from "@widgets/result-panel";

export const FitPage = () => {
  const { fit } = SESSION_STRINGS;
  const live = useLiveCurves();
  // The charts glide to each answer, of a fit's iteration or of a slider's move, so that they move
  // smoothly between answers; the Result panel shows computed answers.
  const drawn = useGlidingCurves(live, useChartMotion());
  const control = useFitControl();
  const guess = useGuess();

  return (
    <>
      <title>{`${fit.pageTitle} · ${SHARED_STRINGS.appName}`}</title>
      <div className="grid grid-cols-1 items-start gap-4 min-[1200px]:grid-cols-[minmax(0,1fr)_600px]">
        <div className="flex min-w-0 flex-col gap-3">
          <DataBar />
          <ChartGrid live={drawn} />
        </div>
        <aside
          aria-label={fit.panelTitle}
          className="flex min-w-0 flex-col gap-3"
        >
          <FitPanel control={control} guess={guess} />
          <div className="grid grid-cols-1 gap-3 min-[640px]:grid-cols-2">
            <ParametersPanel />
            <ModelPanel />
          </div>
          <ResultPanel live={live} />
        </aside>
      </div>
    </>
  );
};
