import { useState } from "react";

import {
  type FitRun,
  modeLabel,
  type ParameterRow,
  parameterRows,
  ParameterStatusBadge,
  quantityChart,
  SESSION_STRINGS,
  useModels,
  useSessionStore,
} from "@entities/session";
import type { Quantity, Schema } from "@shared/api";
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
import { modeOf, runKey, useRunCurves } from "../model/use-run-curves";

const text = RESULTS_STRINGS.runs;
const { data: dataText } = SHARED_STRINGS;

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
  samePoints: own,
  curveA,
  curveB,
}: {
  quantity: Quantity;
  nameA: string;
  nameB: string;
  requestA: Schema<"CalcRequest"> | null;
  requestB: Schema<"CalcRequest"> | null;
  samePoints: boolean;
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
type Curve = Schema<"CalcResponse"> | null | undefined;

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

interface Compared {
  runs: readonly FitRun[];
  names: ReadonlyMap<FitRun, string>;
  a: FitRun;
  b: FitRun;
  setA: (run: string) => void;
  setB: (run: string) => void;
  models: Models;
  requestA: Schema<"CalcRequest"> | null;
  requestB: Schema<"CalcRequest"> | null;
  samePoints: boolean;
  curveA: { data: Curve; isError: boolean };
  curveB: { data: Curve; isError: boolean };
}

const Comparison = ({
  runs,
  names,
  a,
  b,
  setA,
  setB,
  models,
  requestA,
  requestB,
  samePoints,
  curveA,
  curveB,
}: Compared) => {
  const nameA = names.get(a) ?? "";
  const nameB = names.get(b) ?? "";
  const modeA = modeOf(a, models);
  const modeB = modeOf(b, models);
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
      <PointsNote same={a === b} otherPoints={!samePoints} />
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
            samePoints={samePoints}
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

/** The other runs are earlier fits, never the result of the current values. Not printed. */
export const RunComparison = () => {
  const runs = useSessionStore((state) => state.runs);
  // Only the finished result, so that a fit's iterations on another screen render nothing here.
  const current = useSessionStore((state) =>
    state.fit.status === "done" ? state.fit.result : null,
  );
  const models = useModels().data?.models;
  const [chosenA, setA] = useState<string | null>(null);
  const [chosenB, setB] = useState<string | null>(null);
  const a = chosenRun(runs, chosenA, -2);
  const b = chosenRun(runs, chosenB, -1);
  const { requestA, requestB, curveA, curveB, samePoints } = useRunCurves(
    a,
    b,
    models,
  );

  if (runs.length === 0) {
    return null;
  }
  const names = runNames(runs, models, current);
  const subtitle = runs.length < 2 ? text.oneRun : text.subtitle(runs.length);
  const compared = a !== undefined && b !== undefined && runs.length >= 2;

  return (
    <div className="print:hidden">
      <Panel title={text.title} subtitle={subtitle}>
        <p className="m-0 mt-2 text-sm text-muted-foreground">{text.note}</p>
        {compared && (
          <Comparison
            runs={runs}
            names={names}
            a={a}
            b={b}
            setA={setA}
            setB={setB}
            models={models}
            requestA={requestA}
            requestB={requestB}
            samePoints={samePoints}
            curveA={curveA}
            curveB={curveB}
          />
        )}
      </Panel>
    </div>
  );
};
