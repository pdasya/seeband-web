import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { FIT_MODEL_STRINGS, fitModeOf } from "@entities/fit-model";
import {
  calcRequest,
  fitBadge,
  type FitRun,
  modeLabel,
  type ParameterRow,
  parameterRows,
  ParameterStatusBadge,
  quantityChart,
  rmseSymbol,
  rmseText,
  SESSION_STRINGS,
  useModels,
  useSessionStore,
} from "@entities/session";
import { apiClient, type Quantity, type Schema, unwrap } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { formatNumber } from "@shared/lib/numbers";
import { Subscripted } from "@shared/lib/subscripts";
import { Panel } from "@shared/ui/layout";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@shared/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@shared/ui/table";
import { TransportChart } from "@shared/ui/transport-chart";

import { RESULTS_STRINGS } from "../config/strings";

const text = RESULTS_STRINGS.runs;
const { data: dataText } = SHARED_STRINGS;
const { model: modelText } = FIT_MODEL_STRINGS;

const scatteringName = (id: string | null): string => {
  if (id === null) {
    return text.noScattering;
  }
  const known: Record<string, string> = modelText.scatteringNames;

  return known[id] ?? id;
};

/** Its end time and number, as numbering starts again with a restored session. */
const runKey = (run: FitRun): string =>
  `${run.finishedAt}#${String(run.number)}`;

const modeOf = (
  run: FitRun,
  models: readonly Schema<"ModelResponse">[] | undefined,
) =>
  fitModeOf(
    models?.find(({ id }) => id === run.selection.model),
    run.selection.fitMode,
  );

const runName = (
  run: FitRun,
  mode: Schema<"FitModeResponse"> | undefined,
  current: Schema<"FitResponse"> | null,
): string =>
  text.runName(
    run.number,
    new Date(run.finishedAt).toLocaleTimeString("en-GB"),
    [
      mode === undefined ? null : modeLabel(mode),
      run.selection.scattering === null
        ? null
        : scatteringName(run.selection.scattering),
    ]
      .filter((part) => part !== null)
      .join(", "),
    run.result === current,
  );

const requestOf = (
  run: FitRun | undefined,
  models: readonly Schema<"ModelResponse">[] | undefined,
): Schema<"CalcRequest"> | null => {
  const mode = run === undefined ? undefined : modeOf(run, models);

  return run === undefined || mode === undefined
    ? null
    : calcRequest(
        {
          selection: run.selection,
          parameters: { [mode.id]: run.parameters },
          data: run.data,
          interpolation: run.interpolation,
        },
        models,
      );
};

/** Asked once: a run never changes, so neither does its answer. */
const useRunCurve = (
  request: Schema<"CalcRequest"> | null,
  run: FitRun | undefined,
) =>
  useQuery({
    queryKey: ["run-curve", run === undefined ? null : runKey(run)],
    queryFn: () =>
      request === null
        ? Promise.resolve(null)
        : unwrap(apiClient.POST("/api/calc", { body: request })),
    enabled: request !== null,
    staleTime: Number.POSITIVE_INFINITY,
    retry: 1,
  });

const statusText = (
  run: FitRun,
  mode: Schema<"FitModeResponse"> | undefined,
) => {
  const badge = fitBadge(
    { status: "done", result: run.result },
    mode?.iterative === true,
  );

  if (badge === null) {
    return text.none;
  }
  const words = SHARED_STRINGS.status[badge.status];

  return badge.detail === undefined ? words : `${words} ${badge.detail}`;
};

const rangeText = (run: FitRun): string => {
  const { minTemperatureK: low, maxTemperatureK: high } = run.selection;

  return low === null || high === null
    ? text.none
    : text.rangeValue(formatNumber(low), formatNumber(high));
};

const samePoints = (
  a: Schema<"CalcRequest"> | null,
  b: Schema<"CalcRequest"> | null,
): boolean =>
  a !== null &&
  b !== null &&
  JSON.stringify(a.measurements) === JSON.stringify(b.measurements);

const RunSelect = ({
  label,
  runs,
  names,
  value,
  onChange,
}: {
  label: string;
  runs: readonly FitRun[];
  names: ReadonlyMap<FitRun, string>;
  value: string;
  onChange: (run: string) => void;
}) => (
  <label className="flex min-w-0 flex-1 flex-col gap-1 text-xs text-muted-foreground">
    {label}
    <Select value={value} onValueChange={onChange}>
      <SelectTrigger className="w-full" aria-label={label}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {runs.map((run) => (
          <SelectItem key={runKey(run)} value={runKey(run)}>
            {names.get(run)}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  </label>
);

const rowsOf = (
  run: FitRun,
  mode: Schema<"FitModeResponse"> | undefined,
): ParameterRow[] =>
  mode === undefined
    ? []
    : parameterRows({
        mode,
        scattering: run.selection.scattering,
        saved: run.parameters,
        fit: { status: "done", result: run.result },
        custom: run.customBounds,
        held: run.held,
        selection: run.selection,
      });

const Cell = ({ row }: { row: ParameterRow | undefined }) => {
  if (row === undefined) {
    return <TableCell className="text-muted-foreground">{text.none}</TableCell>;
  }

  return (
    <TableCell>
      <span className="inline-flex flex-wrap items-center gap-1.5">
        <span className="font-mono">{row.value}</span>
        <ParameterStatusBadge status={row.status} />
      </span>
    </TableCell>
  );
};

const QuantityChart = ({
  quantity,
  nameA,
  nameB,
  requestA,
  requestB,
  curveA,
  curveB,
}: {
  quantity: Quantity;
  nameA: string;
  nameB: string;
  requestA: Schema<"CalcRequest"> | null;
  requestB: Schema<"CalcRequest"> | null;
  curveA: Schema<"CalcResponse"> | null | undefined;
  curveB: Schema<"CalcResponse"> | null | undefined;
}) => {
  const { curve, factor, axis } = quantityChart(quantity);
  const scaled = (values: readonly (number | null)[]) =>
    values.map((value) => (value === null ? null : value * factor));
  const pointsOf = (request: Schema<"CalcRequest"> | null, name: string) => {
    const points = request?.measurements?.[quantity];

    return points === undefined
      ? null
      : {
          label: text.pointsOf(name),
          temperatureK: points.temperature_k,
          values: scaled(points.values),
        };
  };
  const curveOf = (
    answer: Schema<"CalcResponse"> | null | undefined,
    name: string,
    dashed: boolean,
  ) => {
    const values = answer?.curves[curve];

    return answer == null || values === undefined
      ? []
      : [
          {
            id: dashed ? "run-b" : "run-a",
            label: name,
            temperatureK: answer.temperature_k,
            values: scaled(values),
            color: dashed ? ("orange" as const) : ("blue" as const),
            dashed,
          },
        ];
  };
  const own = samePoints(requestA, requestB);

  return (
    <figure className="m-0 min-w-0 flex-[1_1_320px]">
      <figcaption className="text-sm font-medium">
        {dataText.quantities[quantity].title}
      </figcaption>
      <TransportChart
        curves={[
          ...curveOf(curveA, nameA, false),
          ...curveOf(curveB, nameB, true),
        ]}
        measurements={pointsOf(requestA, own ? text.bothRuns : nameA)}
        interpolated={own ? null : pointsOf(requestB, nameB)}
        xAxisTitle={SESSION_STRINGS.chart.temperatureAxis}
        yAxisTitle={axis}
        description={text.chartDescription(
          dataText.quantities[quantity].title,
          nameA,
          nameB,
        )}
        failedText={SESSION_STRINGS.chart.failed}
      />
    </figure>
  );
};

/** The other runs are earlier fits, never the result of the current values. Not printed. */
export const RunComparison = () => {
  const runs = useSessionStore((state) => state.runs);
  const fit = useSessionStore((state) => state.fit);
  const { data: models } = useModels();
  const [chosenA, setA] = useState<string | null>(null);
  const [chosenB, setB] = useState<string | null>(null);
  const a = runs.find((run) => runKey(run) === chosenA) ?? runs.at(-2);
  const b = runs.find((run) => runKey(run) === chosenB) ?? runs.at(-1);
  const requestA = requestOf(a, models?.models);
  const requestB = requestOf(b, models?.models);
  const curveA = useRunCurve(requestA, a);
  const curveB = useRunCurve(requestB, b);

  if (runs.length === 0) {
    return null;
  }
  const current = fit.status === "done" ? fit.result : null;
  const names = new Map(
    runs.map((run) => [
      run,
      runName(run, modeOf(run, models?.models), current),
    ]),
  );
  const subtitle = runs.length < 2 ? text.oneRun : text.subtitle(runs.length);

  if (a === undefined || b === undefined || runs.length < 2) {
    return (
      <div className="print:hidden">
        <Panel title={text.title} subtitle={subtitle}>
          <p className="m-0 mt-2 text-sm text-muted-foreground">{text.note}</p>
        </Panel>
      </div>
    );
  }

  const nameA = names.get(a) ?? "";
  const nameB = names.get(b) ?? "";
  const modeA = modeOf(a, models?.models);
  const modeB = modeOf(b, models?.models);
  const rowsA = rowsOf(a, modeA);
  const rowsB = rowsOf(b, modeB);
  const parameterNames = [
    ...new Set([...rowsA, ...rowsB].map(({ name }) => name)),
  ];
  const symbolOf = (name: string) =>
    [...rowsA, ...rowsB].find((row) => row.name === name)?.symbol ?? name;
  const quantities = (modeA?.quantities ?? []).filter((quantity) =>
    modeB?.quantities.includes(quantity),
  );
  const rmseOf = (
    answer: Schema<"CalcResponse"> | null | undefined,
    quantity: Quantity,
  ) => {
    const rmse = answer?.rmse[quantity];

    return rmse === undefined ? text.none : rmseText(rmse);
  };
  const facts: { label: string; a: string; b: string }[] = [
    {
      label: text.mode,
      a: modeA === undefined ? text.notOffered : modeLabel(modeA),
      b: modeB === undefined ? text.notOffered : modeLabel(modeB),
    },
    {
      label: text.scattering,
      a: scatteringName(a.selection.scattering),
      b: scatteringName(b.selection.scattering),
    },
    { label: text.range, a: rangeText(a), b: rangeText(b) },
    {
      label: text.interpolation,
      a: a.interpolation.enabled ? text.on : text.off,
      b: b.interpolation.enabled ? text.on : text.off,
    },
    {
      label: text.coreVersion,
      a: a.result.core_version ?? text.none,
      b: b.result.core_version ?? text.none,
    },
    { label: text.status, a: statusText(a, modeA), b: statusText(b, modeB) },
    {
      label: text.iterations,
      a: a.result.iterations == null ? text.none : String(a.result.iterations),
      b: b.result.iterations == null ? text.none : String(b.result.iterations),
    },
    ...quantities.map((quantity) => ({
      label: text.rmse(rmseSymbol(quantity, a.data)),
      a: rmseOf(curveA.data, quantity),
      b: rmseOf(curveB.data, quantity),
    })),
  ];
  const otherPoints = !samePoints(requestA, requestB);

  return (
    <div className="print:hidden">
      <Panel title={text.title} subtitle={subtitle}>
        <p className="m-0 mt-2 text-sm text-muted-foreground">{text.note}</p>
        <div className="mt-3 flex flex-wrap gap-3">
          <RunSelect
            label={text.runA}
            runs={runs}
            names={names}
            value={runKey(a)}
            onChange={setA}
          />
          <RunSelect
            label={text.runB}
            runs={runs}
            names={names}
            value={runKey(b)}
            onChange={setB}
          />
        </div>
        {a === b && (
          <p className="m-0 mt-2 text-sm text-muted-foreground">
            {text.sameRun}
          </p>
        )}
        {a !== b && otherPoints && (
          <p
            role="note"
            className="m-0 mt-2 text-sm text-warning-badge-foreground"
          >
            {text.otherPoints}
          </p>
        )}
        <div className="mt-3">
          <Table aria-label={text.table}>
            <TableHeader>
              <TableRow>
                <TableHead>{text.what}</TableHead>
                <TableHead>{nameA}</TableHead>
                <TableHead>{nameB}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {facts.map((fact) => (
                <TableRow key={fact.label}>
                  <TableCell className="font-medium">
                    <Subscripted text={fact.label} />
                  </TableCell>
                  <TableCell>
                    <Subscripted text={fact.a} />
                  </TableCell>
                  <TableCell>
                    <Subscripted text={fact.b} />
                  </TableCell>
                </TableRow>
              ))}
              {parameterNames.map((name) => (
                <TableRow key={name}>
                  <TableCell className="font-medium">
                    {symbolOf(name)}
                  </TableCell>
                  <Cell row={rowsA.find((row) => row.name === name)} />
                  <Cell row={rowsB.find((row) => row.name === name)} />
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="m-0 mt-2 text-xs text-muted-foreground">
            {text.dashNote}
          </p>
        </div>
        {(curveA.isError || curveB.isError) && (
          <p className="m-0 mt-2 text-xs text-muted-foreground">
            {text.curveFailed}
          </p>
        )}
        <div className="mt-3 flex flex-wrap gap-3">
          {quantities.map((quantity) => (
            <QuantityChart
              key={quantity}
              quantity={quantity}
              nameA={nameA}
              nameB={nameB}
              requestA={requestA}
              requestB={requestB}
              curveA={curveA.data}
              curveB={curveB.data}
            />
          ))}
        </div>
      </Panel>
    </div>
  );
};
