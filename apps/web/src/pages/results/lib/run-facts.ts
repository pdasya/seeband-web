import { FIT_MODEL_STRINGS } from "@entities/fit-model";
import {
  fitBadge,
  type FitRun,
  modeLabel,
  notDescribedText,
  rmseSymbol,
  rmseText,
} from "@entities/session";
import type { Quantity, Schema } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { formatNumber } from "@shared/lib/numbers";

import { RESULTS_STRINGS } from "../config/strings";

const text = RESULTS_STRINGS.runs;
const { model: modelText } = FIT_MODEL_STRINGS;

type Mode = Schema<"FitModeResponse"> | undefined;
type Curve = Schema<"CalcResponse"> | null | undefined;

export interface RunFact {
  label: string;
  a: string;
  b: string;
}

export const scatteringName = (id: string | null): string => {
  if (id === null) {
    return text.noScattering;
  }
  const known: Record<string, string> = modelText.scatteringNames;

  return known[id] ?? id;
};

const statusText = (run: FitRun, mode: Mode) => {
  const fit = { status: "done", result: run.result } as const;
  const badge = fitBadge(fit, mode?.iterative === true);

  if (badge === null) {
    return text.none;
  }
  const words = SHARED_STRINGS.status[badge.status];

  return [
    badge.detail === undefined ? words : `${words} ${badge.detail}`,
    notDescribedText(fit),
  ]
    .filter((part) => part !== null)
    .join("; ");
};

const rangeText = (run: FitRun): string => {
  const { minTemperatureK: low, maxTemperatureK: high } = run.selection;

  return low === null || high === null
    ? text.none
    : text.rangeValue(formatNumber(low), formatNumber(high));
};

const modeText = (mode: Mode): string =>
  mode === undefined ? text.notOffered : modeLabel(mode);

const interpolationText = (run: FitRun): string =>
  run.interpolation.enabled ? text.on : text.off;

const iterationsText = (run: FitRun): string =>
  run.result.iterations == null ? text.none : String(run.result.iterations);

const rmseOf = (answer: Curve, quantity: Quantity): string => {
  const rmse = answer?.rmse[quantity];

  return rmse === undefined ? text.none : rmseText(rmse);
};

/** What the two runs were and how each ended, row by row as the table shows them. */
export const runFacts = ({
  a,
  b,
  modeA,
  modeB,
  quantities,
  curveA,
  curveB,
}: {
  a: FitRun;
  b: FitRun;
  modeA: Mode;
  modeB: Mode;
  quantities: readonly Quantity[];
  curveA: Curve;
  curveB: Curve;
}): RunFact[] => [
  { label: text.mode, a: modeText(modeA), b: modeText(modeB) },
  {
    label: text.scattering,
    a: scatteringName(a.selection.scattering),
    b: scatteringName(b.selection.scattering),
  },
  { label: text.range, a: rangeText(a), b: rangeText(b) },
  {
    label: text.interpolation,
    a: interpolationText(a),
    b: interpolationText(b),
  },
  {
    label: text.coreVersion,
    a: a.result.core_version ?? text.none,
    b: b.result.core_version ?? text.none,
  },
  { label: text.status, a: statusText(a, modeA), b: statusText(b, modeB) },
  { label: text.iterations, a: iterationsText(a), b: iterationsText(b) },
  ...quantities.map((quantity) => ({
    label: text.rmse(rmseSymbol(quantity, a.data)),
    a: rmseOf(curveA, quantity),
    b: rmseOf(curveB, quantity),
  })),
];
