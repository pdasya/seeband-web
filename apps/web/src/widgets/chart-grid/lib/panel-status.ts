import {
  type ChartTab,
  type chartTabView,
  drawsMeasuredCurves,
  isQuantityTab,
  type LiveCalc,
  type LiveCurves,
  PAIRED_POINT_TABS,
  SESSION_STRINGS,
  type SessionState,
} from "@entities/session";

import { failureText } from "./failure-text";

const { chart: text } = SESSION_STRINGS;

type Mode = Parameters<typeof drawsMeasuredCurves>[1];

interface Request {
  error: LiveCalc["error"];
  result: unknown;
  busy: boolean;
  behind?: boolean;
  outdated?: boolean;
  changedAtMs?: number | null;
}

/**
 * Only the measured quantities and the total of S draw the measured curves, so an answer for them
 * does not redraw the others.
 */
export const measuredCurvesFor = (
  tab: ChartTab,
  measured: LiveCalc,
): LiveCalc["result"] =>
  isQuantityTab(tab) ||
  tab === "bands" ||
  tab === "conductivity" ||
  PAIRED_POINT_TABS.includes(tab)
    ? measured.result
    : null;

const requestOnTab = (
  { tab, sweepTab }: { tab: ChartTab; sweepTab: boolean },
  live: LiveCurves,
  derived: LiveCalc,
): Request =>
  tab === "band_diagram" ? live.diagram : sweepTab ? live.sweep : derived;

// Each request the chart draws from says when it fails, so one failure hides no other.
const failuresOf = (requests: readonly Request[]): string[] => [
  ...new Set(
    requests.flatMap(({ error, result }) =>
      error === null
        ? []
        : [
            result === null
              ? failureText(error)
              : `${failureText(error)} ${text.lastCurveStays}`,
          ],
    ),
  ),
];

// The chart shows the latest values once every curve it draws answers them: the earliest of
// their times, or none while one still answers values already left.
const drawnChangedAtMs = (requests: readonly Request[]): number | null => {
  const drawnFrom = requests.filter(({ result }) => result !== null);

  if (drawnFrom.length === 0) {
    return null;
  }

  return drawnFrom.some(({ changedAtMs }) => changedAtMs == null)
    ? null
    : Math.min(...drawnFrom.map(({ changedAtMs }) => changedAtMs ?? 0));
};

export interface PanelStatus {
  failures: string[];
  busy: boolean;
  /** A curve is not, or not yet, that of the current values, so it is not saved as theirs. */
  behind: boolean;
  /** A curve drawn is of earlier values and does not follow them, so it shows pale. */
  outdated: boolean;
  changedAtMs: number | null;
}

/** Only what this chart draws. An RMSE has its own note, and other curves end with their chart. */
export const panelStatus = ({
  tab,
  mode,
  data,
  view,
  live,
  derived,
  sweepTab,
  fitting,
}: {
  tab: ChartTab;
  mode: Mode;
  data: SessionState["data"];
  view: ReturnType<typeof chartTabView>;
  live: LiveCurves;
  derived: LiveCalc;
  sweepTab: boolean;
  fitting: boolean;
}): PanelStatus => {
  const { measured } = live;
  const usesMeasured =
    drawsMeasuredCurves(tab, mode, data) ||
    (isQuantityTab(tab) && view.curves.length > 0);
  const onTab = requestOnTab({ tab, sweepTab }, live, derived);
  const requests = [...(usesMeasured ? [measured] : []), onTab];

  return {
    failures: failuresOf(requests),
    busy: (usesMeasured && measured.busy) || onTab.busy,
    behind: fitting || requests.some(({ behind }) => behind === true),
    // A fit's curves follow its iterations, and pale between two would blink; a failed one does
    // not follow them.
    outdated: requests.some(
      ({ outdated, error }) =>
        outdated === true && (!fitting || error !== null),
    ),
    changedAtMs: drawnChangedAtMs(requests),
  };
};
