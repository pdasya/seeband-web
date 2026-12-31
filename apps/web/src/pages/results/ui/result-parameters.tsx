import { InfoIcon } from "lucide-react";

import type { Selection } from "@entities/fit-model";
import {
  type engineReport,
  type FitState,
  hasFittedValues,
  ParameterStatusBadge,
  type resultRows,
  SESSION_STRINGS,
  type uncertainties,
} from "@entities/session";
import { Subscripted } from "@shared/lib/subscripts";
import { Badge } from "@shared/ui/badge";
import { Panel } from "@shared/ui/layout";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@shared/ui/table";
import { Tooltip, TooltipContent, TooltipTrigger } from "@shared/ui/tooltip";

import { uncertaintyAbout } from "../lib/result-summary";
import { TemperatureInformation } from "./temperature-information";

const { results: text } = SESSION_STRINGS;

type Engine = NonNullable<ReturnType<typeof engineReport>>;
type Rows = ReturnType<typeof resultRows>;
type Spread = ReturnType<typeof uncertainties>;

const UncertaintyHead = ({ about }: { about: string }) => (
  <TableHead className="text-right">
    {/* What ± means, and what it takes as fixed, kept to a hover so the table stays short. */}
    <span className="inline-flex items-center gap-1">
      {text.engine.uncertaintyColumn}
      <Tooltip>
        <TooltipTrigger asChild>
          <button
            type="button"
            className="inline-flex text-muted-foreground"
            aria-label={text.engine.uncertaintyAbout}
          >
            <InfoIcon className="size-3.5" aria-hidden="true" />
          </button>
        </TooltipTrigger>
        <TooltipContent className="max-w-80 text-left">
          <Subscripted text={about} />
        </TooltipContent>
      </Tooltip>
    </span>
  </TableHead>
);

/**
 * One band whose n − p changes with T can give the same S as VB + CB, so Δ rests on n − p being
 * constant, which its range does not test.
 */
const gapRestsOnNetDoping = (name: string, selection: Selection): boolean =>
  name === "band_offset_k" &&
  (selection.bandConfiguration ?? "vb_cb") === "vb_cb";

const UncertaintyCell = ({
  spread,
  conditional,
}: {
  spread: ReturnType<Spread["get"]>;
  conditional: boolean;
}) => (
  <TableCell className="text-right font-mono">
    {spread?.text ?? text.noValue}
    {spread?.varies === true && (
      <>
        <br />
        <Badge variant="warning">{text.engine.differs}</Badge>
      </>
    )}
    {spread !== undefined && conditional && (
      <span className="block text-xs text-muted-foreground">
        {text.engine.constantNetDoping}
      </span>
    )}
  </TableCell>
);

const ResultRow = ({
  row,
  engine,
  spread,
  selection,
}: {
  row: Rows[number];
  engine: Engine | null;
  spread: Spread;
  selection: Selection;
}) => (
  <TableRow>
    <TableCell className="font-medium">
      <span className="inline-flex flex-wrap items-center gap-1.5">
        <Subscripted text={row.symbol} />
      </span>
    </TableCell>
    <TableCell className="whitespace-normal text-muted-foreground">
      <Subscripted text={row.meaning} />
    </TableCell>
    <TableCell className="text-right font-mono">
      {row.value === "" ? text.noValue : row.value}
    </TableCell>
    {engine !== null && (
      <UncertaintyCell
        spread={spread.get(row.name)}
        conditional={gapRestsOnNetDoping(row.name, selection)}
      />
    )}
    <TableCell className="text-right font-mono text-muted-foreground">
      {row.bounds === "" ? text.noValue : row.bounds}
    </TableCell>
    <TableCell className="text-right">
      <ParameterStatusBadge status={row.status} />
    </TableCell>
  </TableRow>
);

const ParameterTable = ({
  engine,
  rows,
  spread,
  selection,
  fit,
}: {
  engine: Engine | null;
  rows: Rows;
  spread: Spread;
  selection: Selection;
  fit: FitState;
}) => (
  <div className="mt-3">
    <Table aria-label={text.parameterTable}>
      <TableHeader>
        <TableRow>
          <TableHead>{text.columns.parameter}</TableHead>
          <TableHead>{text.columns.meaning}</TableHead>
          <TableHead className="text-right">{text.columns.value}</TableHead>
          {engine !== null && (
            <UncertaintyHead
              about={uncertaintyAbout({ engine, rows, selection, fit })}
            />
          )}
          <TableHead className="text-right">{text.columns.bounds}</TableHead>
          <TableHead className="text-right">{text.columns.status}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => (
          <ResultRow
            key={row.name}
            row={row}
            engine={engine}
            spread={spread}
            selection={selection}
          />
        ))}
      </TableBody>
    </Table>
  </div>
);

export const ResultParameters = (props: {
  engine: Engine | null;
  rows: Rows;
  spread: Spread;
  selection: Selection;
  fit: FitState;
}) => {
  const { engine, fit } = props;

  return (
    <Panel title={text.parametersTitle} subtitle={text.parametersSubtitle}>
      <ParameterTable {...props} />
      {/* Beside the statuses it qualifies, rather than after the graphs. */}
      {hasFittedValues(fit) &&
        (engine === null || engine.multistart_incomplete === true) && (
          <p className="m-0 mt-3 text-xs text-muted-foreground">
            {engine === null ? text.uncertaintyNote : text.engineIncompleteNote}
          </p>
        )}
      <TemperatureInformation fit={fit} />
    </Panel>
  );
};
