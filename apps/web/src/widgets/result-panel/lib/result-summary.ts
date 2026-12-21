import {
  FIT_MODEL_STRINGS,
  type fitModeOf,
  heldOf,
  modelLabel,
} from "@entities/fit-model";
import { limitedRanges } from "@entities/measurement";
import {
  countsIterations,
  fitEndNote,
  type LiveCurves,
  parameterRows,
  resultIssues,
  SESSION_STRINGS,
  type SessionState,
} from "@entities/session";
import { QUANTITIES, type Schema } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { formatNumber } from "@shared/lib/numbers";

const { fit } = SESSION_STRINGS;
const { data: dataText } = SHARED_STRINGS;

type Mode = ReturnType<typeof fitModeOf>;
type Selection = SessionState["selection"];
type Measured = LiveCurves["measured"]["result"];

const scatteringName = (id: string): string => {
  const known: Record<string, string> = FIT_MODEL_STRINGS.model.scatteringNames;

  return known[id] ?? id;
};

/** The RMSE of each quantity the result has. */
export const rmseRows = (result: Measured) =>
  QUANTITIES.flatMap((quantity) => {
    // The hook keeps only the RMSE of the measurements the current request sends.
    const rmse = result?.rmse?.[quantity];

    return rmse === undefined ? [] : [{ quantity, rmse }];
  });

export const panelIssues = ({
  mode,
  fitState,
  live,
}: {
  mode: Mode;
  fitState: SessionState["fit"];
  live: LiveCurves;
}) =>
  resultIssues(mode, {
    fit: fitState.status === "done" ? fitState.result.known_issues : [],
    measured: live.measured.result?.known_issues ?? [],
    derived: Object.values(live.derived).flatMap(
      ({ result: curves }) => curves?.known_issues ?? [],
    ),
  });

export const parameterTable = ({
  mode,
  state,
}: {
  mode: Mode;
  state: Pick<
    SessionState,
    "selection" | "parameters" | "fit" | "customBounds" | "held"
  >;
}) =>
  mode === undefined
    ? []
    : parameterRows({
        mode,
        scattering: state.selection.scattering,
        saved: state.parameters[mode.id],
        fit: state.fit,
        custom: state.customBounds[mode.id],
        held: heldOf(state.held, mode),
        selection: state.selection,
      });

const rangeSummary = ({
  minTemperatureK: minK,
  maxTemperatureK: maxK,
}: Selection): string | null =>
  minK === null || maxK === null
    ? null
    : fit.rangeSummary(formatNumber(minK), formatNumber(maxK));

const limitedRangeSummaries = (
  mode: Mode,
  interpolation: SessionState["interpolation"],
): string[] =>
  (mode === undefined ? [] : limitedRanges(interpolation, mode.quantities)).map(
    ({ quantity, minK: low, maxK: high }) =>
      fit.limitedRangeSummary(
        dataText.quantities[quantity].symbol,
        formatNumber(low),
        formatNumber(high),
      ),
  );

/** The model, scattering and temperature range of the result, as one line. */
export const resultSubtitle = ({
  model,
  mode,
  selection,
  interpolation,
}: {
  model: Schema<"ModelResponse"> | undefined;
  mode: Mode;
  selection: Selection;
  interpolation: SessionState["interpolation"];
}): string =>
  [
    model === undefined ? undefined : modelLabel(model.id, selection.bands),
    selection.scattering === null ? null : scatteringName(selection.scattering),
    rangeSummary(selection),
    ...limitedRangeSummaries(mode, interpolation),
  ]
    .filter((part) => part !== null && part !== undefined)
    .join(" · ");

/** Whether the fit counts iterations, and the note on how it ended. */
export const fitProgress = ({
  mode,
  fitState,
  selection,
}: {
  mode: Mode;
  fitState: SessionState["fit"];
  selection: Selection;
}) => ({
  iterative: mode?.iterative === true && countsIterations(fitState, selection),
  endNote: fitEndNote(fitState, mode?.max_iterations ?? null),
});
