import { DataBar } from "@/data/DataBar";
import { ChartGrid } from "@/model/ChartGrid";
import { FitPanel } from "@/model/FitPanel";
import { ModelPanel } from "@/model/ModelPanel";
import { ParametersPanel } from "@/model/ParametersPanel";
import { ResultPanel } from "@/model/ResultPanel";
import { useFitControl } from "@/model/useFitControl";
import { useChartMotion, useGlidingCurves } from "@/model/useGlide";
import { useGuess } from "@/model/useGuess";
import { useLiveCurves } from "@/model/useLiveCurves";
import { STRINGS } from "@/strings";

export function FitPage() {
  const { fit } = STRINGS;
  const live = useLiveCurves();
  // The charts glide to each answer, of a fit's iteration or of a slider's move, so that they move
  // smoothly between answers; the Result panel shows computed answers.
  const drawn = useGlidingCurves(live, useChartMotion());
  const control = useFitControl();
  const guess = useGuess();
  return (
    <>
      <title>{`${fit.pageTitle} · ${STRINGS.appName}`}</title>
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
}
