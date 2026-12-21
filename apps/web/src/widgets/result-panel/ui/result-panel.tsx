import { memo } from "react";
import { Link } from "react-router";

import { fitModeOf } from "@entities/fit-model";
import {
  fitIterations,
  IterationLog,
  rmseGaps,
  SESSION_STRINGS,
  traceOf,
  useModels,
  useProvidedLiveCurves,
  useSessionStore,
} from "@entities/session";
import { ClearResults } from "@features/clear-results";
import { ExportButtons, useExport } from "@features/export";
import { Button } from "@shared/ui/button";
import { Panel } from "@shared/ui/layout";

import {
  fitProgress,
  panelIssues,
  parameterTable,
  resultSubtitle,
  rmseRows,
} from "../lib/result-summary";
import {
  Issues,
  Metrics,
  NoRmseNotes,
  Note,
  ParameterTable,
  RmseNotes,
} from "./result-parts";

const { fit } = SESSION_STRINGS;

const ResultActions = ({
  exporter,
}: {
  exporter: ReturnType<typeof useExport>;
}) => (
  <>
    <div className="mt-4 flex flex-wrap gap-2">
      <Button variant="outline" asChild>
        <Link to="/results">{fit.openResults}</Link>
      </Button>
      <ExportButtons exporter={exporter} />
    </div>
    {exporter.failed && (
      <p role="alert" className="mt-2 mb-0 text-xs text-destructive">
        {SESSION_STRINGS.export.failed}
      </p>
    )}
  </>
);

/**
 * The model's line and the default model's parameters, which arrive with the models: the space is
 * kept for them, so that the actions under them do not move when they come.
 */
const PENDING_HEIGHT_PX = 297;

const useResultState = () => {
  const { data: models, isPending, isError } = useModels();
  const selection = useSessionStore((state) => state.selection);
  const parameters = useSessionStore((state) => state.parameters);
  const data = useSessionStore((state) => state.data);
  const interpolation = useSessionStore((state) => state.interpolation);
  const fitState = useSessionStore((state) => state.fit);
  const customBounds = useSessionStore((state) => state.customBounds);
  const held = useSessionStore((state) => state.held);
  const exporter = useExport();
  const model = models?.models.find(({ id }) => id === selection.model);

  const mode = fitModeOf(model, selection.fitMode);

  return {
    models,
    model,
    mode,
    waiting:
      mode === undefined && !isError && (isPending || selection.model === null),
    state: {
      selection,
      parameters,
      data,
      interpolation,
      fit: fitState,
      customBounds,
      held,
    },
    exporter,
  };
};

/** The computed answers, not the gliding curves the charts draw. */
const ResultPanelView = () => {
  const live = useProvidedLiveCurves();
  const { models, model, mode, waiting, state, exporter } = useResultState();
  const { selection, fit: fitState } = state;
  const gaps = rmseGaps(state, models?.models);
  const rows = rmseRows(live.measured.result);
  const issues = panelIssues({ mode, fitState, live });
  const { iterative, endNote } = fitProgress({ mode, fitState, selection });
  const subtitle = resultSubtitle({
    model,
    mode,
    selection,
    interpolation: state.interpolation,
  });

  return (
    <Panel
      title={fit.result}
      {...(subtitle === "" ? {} : { subtitle })}
      action={<ClearResults />}
    >
      <NoRmseNotes
        rows={rows}
        gaps={gaps}
        failed={live.measured.error !== null}
      />
      {(rows.length > 0 || iterative) && (
        <Metrics
          rows={rows}
          issues={issues}
          data={state.data}
          iterations={
            iterative
              ? { mode, iterations: fitIterations(fitState) }
              : undefined
          }
        />
      )}
      <RmseNotes measured={live.measured} rows={rows} gaps={gaps} />
      <Issues issues={issues.filter(({ place }) => place === "curves")} />
      {endNote !== null && <Note>{endNote}</Note>}
      {waiting && (
        <div aria-hidden="true" style={{ height: PENDING_HEIGHT_PX }} />
      )}
      <ParameterTable table={parameterTable({ mode, state })} />
      <Issues issues={issues.filter(({ place }) => place === "fit")} />
      <IterationLog trace={traceOf(fitState)} mode={mode} />
      <ResultActions exporter={exporter} />
    </Panel>
  );
};

export const ResultPanel = memo(ResultPanelView);
