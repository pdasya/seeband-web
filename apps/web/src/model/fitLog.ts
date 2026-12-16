import { formatNumber } from "@/lib/numbers";
import { boundLimitedText } from "@/model/fitStatus";
import { parameterSymbol, visibleParameters } from "@/model/parameters";
import type { FitModeDescription } from "@/model/selection";
import type { FitState, NetRange } from "@/session/store";
import { engineReport } from "@/model/engineSummary";
import { offsetSymbol, searchedBand, searchedBands } from "@/model/nestedBands";
import { STRINGS } from "@/strings";

const { results: text, data: dataText } = STRINGS;
const { log } = text;

export interface LogStep {
  title: string;
  text: string;
}

/** The iterations a fit went through, as far as it went. */
function iterationsOf(fit: FitState): number | null {
  if (fit.status === "done") {
    return fit.result.iterations ?? null;
  }
  return fit.status === "stopped" || fit.status === "running"
    ? fit.iteration
    : null;
}

function endOf(
  mode: FitModeDescription,
  fit: FitState,
  iterations: number | null,
): LogStep {
  const stopped = {
    title: log.stopped,
    text: iterations === null ? log.stoppedText : log.stoppedAt(iterations),
  };
  if (fit.status === "stopped") {
    return stopped;
  }
  const status = fit.status === "done" ? fit.result.status : null;
  if (status === "stopped") {
    return stopped;
  }
  if (status === "iteration_limit") {
    return {
      title: log.limit,
      text: log.limitText(mode.max_iterations ?? iterations ?? 0),
    };
  }
  if (status === "stalled") {
    return {
      title: STRINGS.status.stalled,
      text: STRINGS.fit.diagnostics.stalled,
    };
  }
  if (status === "not_determined") {
    return {
      title: STRINGS.status.notDetermined,
      text: STRINGS.fit.endNotes.notDetermined,
    };
  }
  if (status === "budget_reached") {
    return {
      title: STRINGS.status.budgetReached,
      text: STRINGS.fit.endNotes.budgetReached,
    };
  }
  if (status !== "converged") {
    return mode.iterative
      ? { title: log.converged, text: log.convergedText }
      : { title: log.done, text: log.singlePass };
  }
  const limited = boundLimitedText(fit);
  return limited === null
    ? { title: STRINGS.status.settled, text: STRINGS.fit.diagnostics.settled }
    : { title: STRINGS.status.settledAtBound, text: limited };
}

/**
 * What a fit did, from its start values to why it ended. The steps are the solver
 * runs of the mode's description, so a new mode needs no change here. A stopped fit ran only its
 * loop.
 */
export function fitLog(
  mode: FitModeDescription,
  scattering: string | null,
  fit: FitState,
  startNet: NetRange | null,
  numerical = false,
  held: readonly string[] = [],
): LogStep[] {
  const iterations = iterationsOf(fit);
  // A held parameter keeps its value, so no step finds it.
  const fitted = new Set(
    visibleParameters(mode, scattering)
      .filter(({ role, name }) => role === "fitted" && !held.includes(name))
      .map(({ name }) => name),
  );
  const ended =
    fit.status === "done" &&
    fit.result.status !== "stopped" &&
    fit.result.status !== "failed";
  const start: LogStep = {
    title: log.start,
    text:
      startNet === null
        ? numerical
          ? log.fromNumerical
          : log.fromValues
        : log.fromNet(
            formatNumber(startNet.min_temperature_k),
            formatNumber(startNet.max_temperature_k),
          ),
  };
  // The shared engine fits every quantity at once from several starts; it has no stages.
  const engine = engineReport(fit);
  if (engine !== null) {
    const symbols = [...fitted].map(parameterSymbol).join(", ");
    const quantities = Object.keys(engine.errors)
      .map(
        (quantity) =>
          dataText.quantities[quantity as keyof typeof dataText.quantities]
            ?.symbol ?? quantity,
      )
      .join(", ");
    const grid = engine.nested;
    if (grid !== null && grid !== undefined) {
      const chosenBy = ["seebeck", "hall"]
        .filter((quantity) => quantity in engine.errors)
        .map(
          (quantity) =>
            dataText.quantities[quantity as keyof typeof dataText.quantities]
              ?.symbol ?? quantity,
        )
        .join(", ");
      // TPB places bands 2 and 3 one at a time on the same grids.
      const three = (grid.bands ?? 2) === 3;
      const searched = searchedBands(grid);
      return [
        start,
        {
          title: three
            ? log.nestedFarBoth(searched)
            : log.nestedFar(searchedBand(grid)),
          text: log.nestedFarText,
        },
        three
          ? { title: log.nestedGrids(grid.points), text: log.nestedGridsText }
          : {
              title: log.nestedGrid(grid.points, searchedBand(grid)),
              text: log.nestedGridText(offsetSymbol(grid)),
            },
        ...(grid.refined > 0
          ? [
              {
                title: log.nestedRefined(grid.refined),
                text: three
                  ? log.nestedRefinedBoth
                  : log.nestedRefinedText(offsetSymbol(grid)),
              },
            ]
          : []),
        {
          title: log.nestedChosen(chosenBy),
          text: three
            ? grid.settled === false
              ? log.nestedUnsettled(searched)
              : log.nestedKeptBands(searched, grid.bands_kept ?? [])
            : grid.band_2_kept
              ? log.nestedKept(searchedBand(grid))
              : log.nestedNotNeeded(searchedBand(grid)),
        },
        endOf(mode, fit, iterations),
      ];
    }
    return [
      {
        ...start,
        text: `${start.text}. ${log.search(Math.max(engine.starts_requested - 1, 0))}`,
      },
      { title: log.joint(quantities), text: log.finds(symbols) },
      endOf(mode, fit, iterations),
    ];
  }
  const stages = mode.stages.flatMap((stage): LogStep[] => {
    const found = stage.parameters.filter((name) => fitted.has(name));
    if (found.length === 0 || (!ended && !stage.repeats)) {
      return [];
    }
    const symbols = found.map(parameterSymbol).join(", ");
    return [
      {
        title: log.stage(dataText.quantities[stage.quantity].symbol),
        text:
          stage.repeats && iterations !== null
            ? log.findsEach(symbols, iterations)
            : log.finds(symbols),
      },
    ];
  });
  return [start, ...stages, endOf(mode, fit, iterations)];
}
