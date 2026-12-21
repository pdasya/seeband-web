import type { ReactNode } from "react";

import { modelLabel, type Selection } from "@entities/fit-model";
import {
  countsIterations,
  type fitChi2,
  type FitState,
  type LiveCalc,
  rmseSymbol,
  rmseText,
  SESSION_STRINGS,
  type SessionState,
} from "@entities/session";
import type { Schema } from "@shared/api";
import { Subscripted } from "@shared/lib/subscripts";

import { rmseDetail } from "../lib/result-summary";
import { scatteringName } from "../lib/run-facts";

const { results: text, fit: fitText } = SESSION_STRINGS;

const Kpi = ({
  label,
  value,
  detail,
}: {
  label: string;
  value: ReactNode;
  detail?: string;
}) => (
  <div className="min-w-0 flex-[1_1_180px] rounded-xl border bg-card px-4 py-3.5 shadow-card">
    <dt className="text-xs text-muted-foreground">
      <Subscripted text={label} />
    </dt>
    <dd className="m-0 text-[22px] font-semibold tracking-[-0.02em] tabular-nums">
      {value}
    </dd>
    {detail !== undefined && (
      <dd className="m-0 text-xs text-muted-foreground">
        <Subscripted text={detail} />
      </dd>
    )}
  </div>
);

const iterationLimit = (mode: Schema<"FitModeResponse">): string =>
  mode.max_iterations === null || mode.max_iterations === undefined
    ? ""
    : fitText.iterationLimit(mode.max_iterations);

export const ResultKpis = ({
  model,
  mode,
  selection,
  fit,
  data,
  measured,
  iterations,
  chi2,
}: {
  model: Schema<"ModelResponse">;
  mode: Schema<"FitModeResponse">;
  selection: Selection;
  fit: FitState;
  data: SessionState["data"];
  measured: LiveCalc;
  iterations: ReactNode;
  chi2: ReturnType<typeof fitChi2>;
}) => (
  <dl className="m-0 flex flex-wrap gap-3">
    <Kpi label={text.model} value={modelLabel(model.id)} detail={model.name} />
    {selection.scattering !== null && (
      <Kpi
        label={text.scattering}
        value={scatteringName(selection.scattering)}
      />
    )}
    {mode.quantities.map((quantity) => {
      const rmse = measured.result?.rmse?.[quantity];

      return (
        <Kpi
          key={quantity}
          label={text.rmse(rmseSymbol(quantity, data))}
          value={rmse === undefined ? text.noValue : rmseText(rmse)}
          detail={rmseDetail({ measured, quantity, data })}
        />
      );
    })}
    {mode.iterative && countsIterations(fit, selection) && (
      <Kpi
        label={text.iterations}
        value={iterations ?? fitText.noIterations}
        detail={iterationLimit(mode)}
      />
    )}
    {chi2 !== null && (
      <Kpi
        label={text.engine.reducedChi2}
        value={chi2.value}
        detail={chi2.detail}
      />
    )}
  </dl>
);
