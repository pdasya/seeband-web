import { LiveCurvesProvider, SESSION_STRINGS } from "@entities/session";
import { SHARED_STRINGS } from "@shared/config";
import { ChartGrid } from "@widgets/chart-grid";
import { DataBar } from "@widgets/data-bar";
import { FitPanel } from "@widgets/fit-panel";
import { ModelPanel } from "@widgets/model-panel";
import { ParametersPanel } from "@widgets/parameters-panel";
import { ResultPanel } from "@widgets/result-panel";

/**
 * Holds no state, so that a step, an answer or a glide's frame renders only the panels that show
 * it. The charts and the Result panel share one set of requests for the curves.
 */
export const FitPage = () => {
  const { fit } = SESSION_STRINGS;

  return (
    <>
      <title>{`${fit.pageTitle} · ${SHARED_STRINGS.appName}`}</title>
      <LiveCurvesProvider>
        <div className="grid grid-cols-1 items-start gap-4 min-[1200px]:grid-cols-[minmax(0,1fr)_600px]">
          <div className="flex min-w-0 flex-col gap-3">
            <DataBar />
            <ChartGrid />
          </div>
          <aside
            aria-label={fit.panelTitle}
            className="flex min-w-0 flex-col gap-3"
          >
            <FitPanel />
            <div className="grid grid-cols-1 gap-3 min-[640px]:grid-cols-2">
              <ParametersPanel />
              <ModelPanel />
            </div>
            <ResultPanel />
          </aside>
        </div>
      </LiveCurvesProvider>
    </>
  );
};
