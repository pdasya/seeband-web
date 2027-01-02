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

import {
  assumptions,
  rowName,
  shownRow,
  tableRows,
  uncertaintyLine,
} from "../lib/parameter-table";
import { uncertaintyAbout } from "../lib/result-summary";
import { TemperatureInformation } from "./temperature-information";

const { results: text } = SESSION_STRINGS;

type Engine = NonNullable<ReturnType<typeof engineReport>>;
type Rows = ReturnType<typeof resultRows>;
type Spread = ReturnType<typeof uncertainties>;

const UncertaintyHead = ({ about }: { about: string }) => (
  <TableHead>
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

const Uncertain = ({ parts }: { parts: readonly string[] }) =>
  parts.length === 2 ? (
    <span className="inline-flex flex-col text-xs/tight">
      {parts.map((part) => (
        <span key={part}>{part}</span>
      ))}
    </span>
  ) : (
    parts[0]
  );

const NameCell = ({
  row,
  name,
  unit,
}: {
  row: Rows[number];
  name: string;
  unit: string;
}) => (
  <TableCell className="w-full pl-0 whitespace-normal">
    <div className="flex flex-col sm:flex-row sm:items-baseline">
      <span className="flex-none text-[15px] font-medium sm:w-16">
        <Subscripted text={row.symbol} />
        {/* A phone has no room for the column. */}
        {unit !== "" && (
          <span className="font-normal text-muted-foreground sm:hidden">
            {`, ${unit}`}
          </span>
        )}
      </span>
      <Tooltip>
        <TooltipTrigger asChild>
          <button
            type="button"
            className="text-left text-xs text-muted-foreground sm:text-sm"
          >
            {name}
          </button>
        </TooltipTrigger>
        <TooltipContent className="max-w-80 text-left">
          <Subscripted text={text.about(row.meaning, row.bounds)} />
        </TooltipContent>
      </Tooltip>
    </div>
    <div className="mt-1 sm:hidden">
      <ParameterStatusBadge status={row.status} />
    </div>
  </TableCell>
);

const ResultRow = ({
  row,
  withUncertainty,
  uncertainty,
  selection,
}: {
  row: Rows[number];
  withUncertainty: boolean;
  uncertainty: ReturnType<Spread["get"]>;
  selection: Selection;
}) => {
  const shown = shownRow(row, uncertainty);

  return (
    <TableRow>
      <NameCell row={row} name={rowName(row, selection)} unit={shown.unit} />
      <TableCell className="pr-0 text-right font-mono text-[15px] font-medium">
        {shown.value}
      </TableCell>
      {withUncertainty && (
        <TableCell className="font-mono text-muted-foreground">
          <Uncertain parts={shown.uncertainty} />
        </TableCell>
      )}
      <TableCell className="text-muted-foreground max-sm:hidden">
        {shown.unit}
      </TableCell>
      <TableCell className="pr-0 text-right max-sm:hidden">
        <ParameterStatusBadge status={row.status} />
      </TableCell>
    </TableRow>
  );
};

interface Props {
  engine: Engine | null;
  rows: Rows;
  spread: Spread;
  selection: Selection;
  fit: FitState;
}

const ParameterTable = ({ engine, rows, spread, selection, fit }: Props) => (
  <Table aria-label={text.parameterTable} className="mt-3">
    <TableHeader>
      <TableRow>
        <TableHead className="pl-0">{text.columns.parameter}</TableHead>
        <TableHead className="pr-0 text-right">{text.columns.value}</TableHead>
        {engine !== null && (
          <UncertaintyHead
            about={uncertaintyAbout({ engine, rows, selection, fit })}
          />
        )}
        <TableHead className="max-sm:hidden">{text.columns.unit}</TableHead>
        <TableHead className="pr-0 text-right max-sm:hidden">
          {text.columns.status}
        </TableHead>
      </TableRow>
    </TableHeader>
    <TableBody>
      {tableRows(rows).map((row) => (
        <ResultRow
          key={row.name}
          row={row}
          withUncertainty={engine !== null}
          uncertainty={engine === null ? undefined : spread.get(row.name)}
          selection={selection}
        />
      ))}
    </TableBody>
  </Table>
);

const Assumed = ({ items }: { items: readonly string[] }) => (
  <dl className="m-0 mt-3 flex flex-wrap gap-x-4 gap-y-1 rounded-lg bg-muted px-3 py-2 text-sm">
    <dt className="text-muted-foreground">{text.assumed.title}</dt>
    {items.map((item) => (
      <dd key={item} className="m-0 whitespace-nowrap">
        <Subscripted text={item} />
      </dd>
    ))}
  </dl>
);

const Small = ({ children }: { children: string }) => (
  <p className="m-0 mt-3 text-xs text-muted-foreground">
    <Subscripted text={children} />
  </p>
);

export const ResultParameters = (props: Props) => {
  const { engine, rows, spread, selection, fit } = props;
  const line = engine === null ? null : uncertaintyLine(rows, spread, engine);
  const assumed = assumptions(rows, selection, fit);

  return (
    <Panel title={text.parametersTitle} subtitle={text.parametersSubtitle}>
      <ParameterTable {...props} />
      {line !== null && <Small>{line}</Small>}
      {/* Beside the statuses it qualifies, rather than after the graphs. */}
      {hasFittedValues(fit) && engine === null && (
        <Small>{text.uncertaintyNote}</Small>
      )}
      {engine?.multistart_incomplete === true && hasFittedValues(fit) && (
        <Small>{text.engineIncompleteNote}</Small>
      )}
      {assumed.length > 0 && <Assumed items={assumed} />}
      <TemperatureInformation fit={fit} />
    </Panel>
  );
};
