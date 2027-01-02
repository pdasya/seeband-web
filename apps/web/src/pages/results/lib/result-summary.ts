import {
  compositionBands,
  FIT_MODEL_STRINGS,
  isComposition,
  modelLabel,
  type Selection,
} from "@entities/fit-model";
import { limitedRanges, MEASUREMENT_STRINGS } from "@entities/measurement";
import {
  type FitState,
  type LiveCalc,
  type resultIssues,
  type resultRows,
  rmseIssueText,
  SESSION_STRINGS,
  type SessionState,
  twoStepNote,
} from "@entities/session";
import { unitSummary } from "@features/export";
import { noticeText } from "@features/load-demo";
import { QUANTITIES, type Quantity, type Schema } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { formatNumber } from "@shared/lib/numbers";

import { scatteringName } from "./run-facts";

const { results: text, fit: fitText } = SESSION_STRINGS;
const { data: dataText } = MEASUREMENT_STRINGS;
const { model: modelText } = FIT_MODEL_STRINGS;

type Mode = Schema<"FitModeResponse">;
type Data = SessionState["data"];
type Rows = ReturnType<typeof resultRows>;

// A change of values on the fit screen ends its result, so "no fit" is about these values.
export const noResultMessage = ({
  isPending,
  isError,
  fit,
}: {
  isPending: boolean;
  isError: boolean;
  fit: FitState;
}): string => {
  if (isPending) {
    return modelText.loading;
  }

  if (isError) {
    return modelText.loadFailed;
  }

  if (fit.status === "idle") {
    return text.noFit;
  }

  return fit.status === "waiting" || fit.status === "running"
    ? text.running
    : text.noValues;
};

/** The demo notices of the data in use, one per quantity loaded from the demo. */
export const demoKeys = (data: Data) =>
  QUANTITIES.flatMap((quantity) => {
    const source = data[quantity]?.source;

    return source?.kind === "demo" ? [source.messageKey] : [];
  });

const rangeSummary = (selection: Selection): string | null => {
  const { minTemperatureK: minK, maxTemperatureK: maxK } = selection;

  return minK === null || maxK === null
    ? null
    : fitText.rangeSummary(formatNumber(minK), formatNumber(maxK));
};

export const resultSubtitle = ({
  demo,
  modelId,
  mode,
  selection,
  interpolation,
  data,
}: {
  demo: boolean;
  modelId: string;
  mode: Mode;
  selection: Selection;
  interpolation: SessionState["interpolation"];
  data: Data;
}): string =>
  text.summary(
    [
      demo ? dataText.demoSource : null,
      modelLabel(modelId),
      selection.scattering === null
        ? null
        : scatteringName(selection.scattering),
      text.modeLabel(
        mode.quantities.map(
          (quantity) => SHARED_STRINGS.data.quantities[quantity].symbol,
        ),
      ),
      rangeSummary(selection),
      ...limitedRanges(interpolation, mode.quantities).map(
        ({ quantity, minK: low, maxK: high }) =>
          fitText.limitedRangeSummary(
            SHARED_STRINGS.data.quantities[quantity].symbol,
            formatNumber(low),
            formatNumber(high),
          ),
      ),
      ...unitSummary(data, mode),
    ].filter((part) => part !== null),
  );

// Keyed by where each comes from, as two unknown issues can read the same.
export const resultNotes = ({
  demo,
  endNote,
  measured,
  issues,
  rows,
}: {
  demo: readonly Parameters<typeof noticeText>[0][];
  endNote: string | null;
  measured: LiveCalc;
  issues: ReturnType<typeof resultIssues>;
  rows: Rows;
}): { key: string; text: string }[] => [
  ...[...new Set(demo)].map((key) => ({
    key: `demo:${key}`,
    text: noticeText(key),
  })),
  ...(endNote === null ? [] : [{ key: "end", text: endNote }]),
  // Its known issues come with the curves, so without them some may be missing.
  ...(measured.error === null
    ? []
    : [{ key: "rmse", text: fitText.rmseFailed }]),
  ...issues.map(({ id, severity, text: issue }) => ({
    key: `issue:${id}`,
    text: text.issue(fitText.issueSeverity[severity], issue),
  })),
  ...(rows.some(({ atBound }) => atBound)
    ? [{ key: "bound", text: fitText.atBoundNote }]
    : []),
];

// Missing data, a failed or pending calculation each say so, and none passes for another.
export const rmseDetail = ({
  measured,
  quantity,
  data,
}: {
  measured: LiveCalc;
  quantity: Quantity;
  data: Data;
}): string => {
  if (measured.stale === true) {
    return fitText.rmseOutdated;
  }
  const issue = rmseIssueText(measured.result, quantity);

  if (issue !== null) {
    return issue;
  }

  if (measured.result?.rmse?.[quantity] !== undefined) {
    return text.inRange;
  }

  if (data[quantity] === undefined) {
    return text.noRmse;
  }

  return measured.error === null ? text.rmseCalculating : text.rmseFailed;
};

export const bandCount = (selection: Selection): number => {
  if (selection.model === "spb" || selection.model === "skb") {
    return 1;
  }

  return isComposition(selection) ? compositionBands(selection).length : 2;
};

/** What ± means, and what it takes as fixed. */
export const uncertaintyAbout = ({
  engine,
  rows,
  selection,
  fit,
}: {
  engine: Parameters<typeof twoStepNote>[0]["engine"];
  rows: Rows;
  selection: Selection;
  fit: FitState;
}): string =>
  [
    text.engineUncertaintyNote,
    twoStepNote({
      engine,
      rows,
      bands: bandCount(selection),
      scattering: selection.scattering,
      held: fit.status === "done" ? (fit.result.held ?? []) : [],
    }),
  ]
    .filter((note) => note !== null)
    .join(" ");
