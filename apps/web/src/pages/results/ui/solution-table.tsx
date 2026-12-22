import { SESSION_STRINGS, type solutionTable } from "@entities/session";
import { Subscripted } from "@shared/lib/subscripts";
import { Badge } from "@shared/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@shared/ui/table";

const text = SESSION_STRINGS.results.engine;

export type Solutions = NonNullable<ReturnType<typeof solutionTable>>;
type Column = Solutions["columns"][number];
type Row = Solutions["rows"][number];

const statusVariant = (
  status: Column["status"],
): "info" | "neutral" | "warning" => {
  if (status === "exact_twin") {
    return "info";
  }

  return status === "refined" ? "neutral" : "warning";
};

const ColumnHead = ({ column }: { column: Column }) => (
  <TableHead className="text-right">
    <div className="flex flex-col items-end gap-1 py-1">
      <span className="font-semibold text-foreground">{column.label}</span>
      <span className="font-mono text-xs">
        <Subscripted text={column.chi2} />
      </span>
      <Badge variant={statusVariant(column.status)}>
        {`${text.statuses[column.status]} · ${column.start}`}
      </Badge>
    </div>
  </TableHead>
);

const SolutionRow = ({
  row,
  columns,
}: {
  row: Row;
  columns: Solutions["columns"];
}) => (
  <TableRow
    data-varies={row.varies ? "" : undefined}
    className={
      row.varies
        ? "bg-warning-background hover:bg-warning-background"
        : undefined
    }
  >
    <TableCell className="font-medium">
      <Subscripted text={row.symbol} />
      {row.unit !== "" && (
        <span className="font-normal text-muted-foreground">
          {`, ${row.unit}`}
        </span>
      )}
      {row.varies && <span className="sr-only">{`, ${text.differs}`}</span>}
    </TableCell>
    {row.values.map((value, at) => (
      <TableCell
        key={columns[at]?.label ?? at}
        className="text-right font-mono"
      >
        {value}
      </TableCell>
    ))}
  </TableRow>
);

export const SolutionTable = ({ table }: { table: Solutions }) => (
  <div className="mt-3">
    <Table aria-label={text.table}>
      <TableHeader>
        <TableRow>
          <TableHead>{text.parameter}</TableHead>
          {table.columns.map((column) => (
            <ColumnHead key={column.label} column={column} />
          ))}
        </TableRow>
      </TableHeader>
      <TableBody>
        {table.rows.map((row) => (
          <SolutionRow key={row.name} row={row} columns={table.columns} />
        ))}
      </TableBody>
    </Table>
  </div>
);

export const SolutionNotes = ({
  varies,
  statuses,
}: {
  varies: boolean;
  statuses: ReadonlySet<Column["status"]>;
}) => (
  <div className="mt-2 flex flex-col gap-1 text-xs text-muted-foreground">
    {varies && (
      <p className="m-0">
        <span className="mr-1.5 rounded border border-warning-border bg-warning-background px-1.5 text-warning-badge-foreground">
          {text.legendVaries}
        </span>
        {text.legendVariesText}
      </p>
    )}
    {statuses.has("exact_twin") && (
      <p className="m-0">
        <Subscripted text={text.exactTwinNote} />
      </p>
    )}
    {(statuses.has("stalled") || statuses.has("cut_short")) && (
      <p className="m-0">
        <Subscripted text={text.cutShortNote} />
      </p>
    )}
    {statuses.has("not_refined") && (
      <p className="m-0">
        <Subscripted text={text.notRefinedNote} />
      </p>
    )}
  </div>
);
