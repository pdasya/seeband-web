import {
  offsetSymbol,
  parameterSymbol,
  searchedBand,
  searchedBands,
  visibleParameters,
} from "@entities/fit-model/@x/session";
import type { Schema } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { formatNumber } from "@shared/lib/numbers";

import { SESSION_STRINGS } from "../config/strings";
import type { FitState } from "../model/store";
import { engineReport } from "./engine-summary";
import { boundLimitedText } from "./fit-status";
import { notDeterminedNote } from "./open-reason";

const { results: text } = SESSION_STRINGS;
const { data: dataText } = SHARED_STRINGS;
const { log } = text;

export interface LogStep {
  title: string;
  text: string;
}

const iterationsOf = (fit: FitState): number | null => {
  if (fit.status === "done") {
    return fit.result.iterations ?? null;
  }

  return fit.status === "stopped" || fit.status === "running"
    ? fit.iteration
    : null;
};

const stoppedStep = (iterations: number | null): LogStep => ({
  title: log.stopped,
  text: iterations === null ? log.stoppedText : log.stoppedAt(iterations),
});

const convergedStep = (fit: FitState): LogStep => {
  const limited = boundLimitedText(fit);

  return limited === null
    ? {
        title: SHARED_STRINGS.status.settled,
        text: SESSION_STRINGS.fit.diagnostics.settled,
      }
    : { title: SHARED_STRINGS.status.settledAtBound, text: limited };
};

const unsettledStep = (
  status: string | null,
  mode: Schema<"FitModeResponse">,
  iterations: number | null,
): LogStep => {
  if (status === "iteration_limit") {
    return {
      title: log.limit,
      text: log.limitText(mode.max_iterations ?? iterations ?? 0),
    };
  }

  if (status === "stalled") {
    return {
      title: SHARED_STRINGS.status.stalled,
      text: SESSION_STRINGS.fit.diagnostics.stalled,
    };
  }

  if (status === "budget_reached") {
    return {
      title: SHARED_STRINGS.status.budgetReached,
      text: SESSION_STRINGS.fit.endNotes.budgetReached,
    };
  }

  return mode.iterative
    ? { title: log.converged, text: log.convergedText }
    : { title: log.done, text: log.singlePass };
};

const endOf = (
  mode: Schema<"FitModeResponse">,
  fit: FitState,
  iterations: number | null,
): LogStep => {
  const status = fit.status === "done" ? fit.result.status : null;

  if (fit.status === "stopped" || status === "stopped") {
    return stoppedStep(iterations);
  }

  if (fit.status === "done" && status === "not_determined") {
    return {
      title: SHARED_STRINGS.status.notDetermined,
      text: notDeterminedNote(fit.result, mode),
    };
  }

  return status === "converged"
    ? convergedStep(fit)
    : unsettledStep(status, mode, iterations);
};

const startStep = (
  startNet: Schema<"NetRange"> | null,
  numerical: boolean,
): LogStep => ({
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
});

type EngineReport = NonNullable<ReturnType<typeof engineReport>>;
type NestedGrid = NonNullable<EngineReport["nested"]>;

const quantitySymbol = (quantity: string): string =>
  dataText.quantities[quantity as keyof typeof dataText.quantities]?.symbol ??
  quantity;

const nestedChosenText = (grid: NestedGrid): string => {
  const searched = searchedBands(grid);

  if ((grid.bands ?? 2) === 3) {
    return grid.settled === false
      ? log.nestedUnsettled(searched)
      : log.nestedKeptBands(searched, grid.bands_kept ?? []);
  }

  return grid.band_2_kept
    ? log.nestedKept(searchedBand(grid))
    : log.nestedNotNeeded(searchedBand(grid));
};

const searchStep = (grid: NestedGrid, three: boolean): LogStep => {
  if (three) {
    return { title: log.nestedGrids(grid.points), text: log.nestedGridsText };
  }

  return grid.search === "net"
    ? {
        title: log.nestedNet(grid.proposals ?? 0, searchedBand(grid)),
        text: log.nestedNetText(offsetSymbol(grid), grid.proposals ?? 0),
      }
    : {
        title: log.nestedGrid(grid.points, searchedBand(grid)),
        text: log.nestedGridText(offsetSymbol(grid)),
      };
};

const refinedText = (grid: NestedGrid, three: boolean): string => {
  if (three) {
    return log.nestedRefinedBoth;
  }

  return grid.search === "net"
    ? log.nestedRefinedNetText(offsetSymbol(grid))
    : log.nestedRefinedText(offsetSymbol(grid));
};

const nestedSteps = (engine: EngineReport, grid: NestedGrid): LogStep[] => {
  const chosenBy = ["seebeck", "hall"]
    .filter((quantity) => quantity in engine.errors)
    .map(quantitySymbol)
    .join(", ");
  // TPB places bands 2 and 3 one at a time on the same grids.
  const three = (grid.bands ?? 2) === 3;
  const searched = searchedBands(grid);

  return [
    {
      title: three
        ? log.nestedFarBoth(searched)
        : log.nestedFar(searchedBand(grid)),
      text: log.nestedFarText,
    },
    searchStep(grid, three),
    ...(grid.refined > 0
      ? [
          {
            title: log.nestedRefined(grid.refined),
            text: refinedText(grid, three),
          },
        ]
      : []),
    { title: log.nestedChosen(chosenBy), text: nestedChosenText(grid) },
  ];
};

// How the core says that a held value kept the bands off their search (`fit_off_grid`).
const NOT_SEARCHED = "so the bands were not searched on a grid";

const engineSteps = (
  engine: EngineReport,
  start: LogStep,
  fitted: ReadonlySet<string>,
  message: string,
): LogStep[] => {
  const grid = engine.nested;

  if (grid !== null && grid !== undefined) {
    return [start, ...nestedSteps(engine, grid)];
  }
  // A two-step fit holds what S found while the other curves set the rest.
  const fromS =
    engine.band_parameters_from === "seebeck"
      ? (engine.conditional_on ?? []).filter((name) => fitted.has(name))
      : [];
  const symbols = [...fitted]
    .filter((name) => !fromS.includes(name))
    .map(parameterSymbol)
    .join(", ");
  const quantities = Object.keys(engine.errors).map(quantitySymbol).join(", ");

  return [
    {
      ...start,
      text: `${start.text}. ${log.search(Math.max(engine.starts_requested - 1, 0))}`,
    },
    ...(message.includes(NOT_SEARCHED)
      ? [{ title: log.notSearched, text: log.notSearchedText }]
      : []),
    ...(fromS.length > 0
      ? [
          {
            title: log.stage(quantitySymbol("seebeck")),
            text: log.finds(fromS.map(parameterSymbol).join(", ")),
          },
        ]
      : []),
    { title: log.joint(quantities), text: log.finds(symbols) },
  ];
};

const stageSteps = (
  mode: Schema<"FitModeResponse">,
  fit: FitState,
  fitted: ReadonlySet<string>,
  iterations: number | null,
): LogStep[] => {
  const ended =
    fit.status === "done" &&
    fit.result.status !== "stopped" &&
    fit.result.status !== "failed";

  return mode.stages.flatMap((stage): LogStep[] => {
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
};

/** Steps come from the description's solver runs; a stopped fit ran only its loop. */
export const fitLog = ({
  mode,
  scattering,
  fit,
  startNet,
  numerical = false,
  held = [],
}: {
  mode: Schema<"FitModeResponse">;
  scattering: string | null;
  fit: FitState;
  startNet: Schema<"NetRange"> | null;
  numerical?: boolean | undefined;
  held?: readonly string[] | undefined;
}): LogStep[] => {
  const iterations = iterationsOf(fit);
  // A held parameter keeps its value, so no step finds it.
  const fitted = new Set(
    visibleParameters(mode, scattering)
      .filter(({ role, name }) => role === "fitted" && !held.includes(name))
      .map(({ name }) => name),
  );
  const start = startStep(startNet, numerical);
  // The shared engine fits every quantity at once from several starts; it has no stages.
  const engine = engineReport(fit);
  const steps =
    engine === null
      ? [start, ...stageSteps(mode, fit, fitted, iterations)]
      : engineSteps(
          engine,
          start,
          fitted,
          fit.status === "done" ? (fit.result.message ?? "") : "",
        );

  return [...steps, endOf(mode, fit, iterations)];
};
