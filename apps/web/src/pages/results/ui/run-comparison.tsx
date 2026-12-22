import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";

import { fitModeOf } from "@entities/fit-model";
import {
  calcRequest,
  type FitRun,
  modeLabel,
  type ParameterRow,
  parameterRows,
  ParameterStatusBadge,
  quantityChart,
  SESSION_STRINGS,
  useModels,
  useModelsOf,
  useSessionStore,
} from "@entities/session";
import { apiClient, type Quantity, type Schema, unwrap } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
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
import { type RunFact, runFacts, scatteringName } from "../lib/run-facts";

const text = RESULTS_STRINGS.runs;
const { data: dataText } = SHARED_STRINGS;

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

/**
 * Asked once: a run never changes, so neither does its answer. With the shared rule for retries,
 * which leaves a 429 to its own Retry-After rather than repeating it at once.
 */
const useRunCurve = (
  request: Schema<"CalcRequest"> | null,
  run: FitRun | undefined,
  enabled: boolean,
) =>
  useQuery({
    queryKey: ["run-curve", run === undefined ? null : runKey(run)],
    queryFn: () =>
      request === null
        ? Promise.resolve(null)
        : unwrap(apiClient.POST("/api/calc", { body: request })),
    enabled: enabled && request !== null,
    staleTime: Number.POSITIVE_INFINITY,
  });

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

type Models = readonly Schema<"ModelResponse">[] | undefined;

const ComparisonTable = ({
  nameA,
  nameB,
  facts,
  rowsA,
  rowsB,
}: {
  nameA: string;
  nameB: string;
  facts: readonly RunFact[];
  rowsA: readonly ParameterRow[];
  rowsB: readonly ParameterRow[];
}) => {
  const parameterNames = [
    ...new Set([...rowsA, ...rowsB].map(({ name }) => name)),
  ];
  const symbolOf = (name: string) =>
    [...rowsA, ...rowsB].find((row) => row.name === name)?.symbol ?? name;

  return (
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
              <TableCell className="font-medium">{symbolOf(name)}</TableCell>
              <Cell row={rowsA.find((row) => row.name === name)} />
              <Cell row={rowsB.find((row) => row.name === name)} />
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <p className="m-0 mt-2 text-xs text-muted-foreground">{text.dashNote}</p>
    </div>
  );
};

const PointsNote = ({
  same,
  otherPoints,
}: {
  same: boolean;
  otherPoints: boolean;
}) => (
  <>
    {same && (
      <p className="m-0 mt-2 text-sm text-muted-foreground">{text.sameRun}</p>
    )}
    {!same && otherPoints && (
      <p role="note" className="m-0 mt-2 text-sm text-warning-badge-foreground">
        {text.otherPoints}
      </p>
    )}
  </>
);

const RunSelects = ({
  runs,
  names,
  a,
  b,
  setA,
  setB,
}: {
  runs: readonly FitRun[];
  names: ReadonlyMap<FitRun, string>;
  a: FitRun;
  b: FitRun;
  setA: (run: string) => void;
  setB: (run: string) => void;
}) => (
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
);

type ComparedRun = ReturnType<typeof useComparedRun> & { run: FitRun };

const Comparison = ({
  runs,
  names,
  a: {
    run: a,
    models: modelsA,
    request: requestA,
    curve: curveA,
    setRun: setA,
  },
  b: {
    run: b,
    models: modelsB,
    request: requestB,
    curve: curveB,
    setRun: setB,
  },
}: {
  runs: readonly FitRun[];
  names: ReadonlyMap<FitRun, string>;
  a: ComparedRun;
  b: ComparedRun;
}) => {
  const nameA = names.get(a) ?? "";
  const nameB = names.get(b) ?? "";
  const modeA = modeOf(a, modelsA);
  const modeB = modeOf(b, modelsB);
  const quantities = (modeA?.quantities ?? []).filter((quantity) =>
    modeB?.quantities.includes(quantity),
  );
  const facts = runFacts({
    a,
    b,
    modeA,
    modeB,
    quantities,
    curveA: curveA.data,
    curveB: curveB.data,
  });

  return (
    <>
      <RunSelects
        runs={runs}
        names={names}
        a={a}
        b={b}
        setA={setA}
        setB={setB}
      />
      <PointsNote
        same={a === b}
        otherPoints={!samePoints(requestA, requestB)}
      />
      <ComparisonTable
        nameA={nameA}
        nameB={nameB}
        facts={facts}
        rowsA={rowsOf(a, modeA)}
        rowsB={rowsOf(b, modeB)}
      />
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
    </>
  );
};

/** The run chosen by its key, or the one this far from the end before any is chosen. */
const chosenRun = (
  runs: readonly FitRun[],
  chosen: string | null,
  fromEnd: number,
): FitRun | undefined =>
  runs.find((run) => runKey(run) === chosen) ?? runs.at(fromEnd);

const runNames = (
  runs: readonly FitRun[],
  models: Models,
  current: Schema<"FitResponse"> | null,
): Map<FitRun, string> =>
  new Map(runs.map((run) => [run, runName(run, modeOf(run, models), current)]));

/** The run on one side of the comparison, with the descriptions of its own model and its curves. */
const useComparedRun = (
  runs: readonly FitRun[],
  fromEnd: number,
  asks: boolean,
) => {
  const session = useSessionStore((state) => state.selection);
  const [chosen, setRun] = useState<string | null>(null);
  const run = chosenRun(runs, chosen, fromEnd);
  const models = useModelsOf(run?.selection ?? session).data?.models;
  const request = useMemo(() => requestOf(run, models), [run, models]);

  return {
    run,
    models,
    request,
    curve: useRunCurve(request, run, asks),
    setRun,
  };
};

/** The other runs are earlier fits, never the result of the current values. Not printed. */
export const RunComparison = () => {
  const runs = useSessionStore((state) => state.runs);
  // Only the finished result, so that a fit's iterations on another screen render nothing here.
  const current = useSessionStore((state) =>
    state.fit.status === "done" ? state.fit.result : null,
  );
  const models = useModels().data?.models;
  const a = useComparedRun(runs, -2, true);
  // Results already asks for its measured curves, its derived curves and a sweep, and a client
  // may have four calculations at once, so the second run's curve waits for the first's answer.
  const b = useComparedRun(runs, -1, a.request === null || !a.curve.isPending);

  if (runs.length === 0) {
    return null;
  }
  const names = runNames(runs, models, current);
  const subtitle = runs.length < 2 ? text.oneRun : text.subtitle(runs.length);

  return (
    <div className="print:hidden">
      <Panel title={text.title} subtitle={subtitle}>
        <p className="m-0 mt-2 text-sm text-muted-foreground">{text.note}</p>
        {a.run !== undefined && b.run !== undefined && runs.length >= 2 && (
          <Comparison
            runs={runs}
            names={names}
            a={{ ...a, run: a.run }}
            b={{ ...b, run: b.run }}
          />
        )}
      </Panel>
    </div>
  );
};
