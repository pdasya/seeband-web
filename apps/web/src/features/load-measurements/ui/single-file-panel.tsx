import {
  AlertCircleIcon,
  LoaderCircleIcon,
  Table2Icon,
  TriangleAlertIcon,
  XIcon,
} from "lucide-react";
import type { ReactNode } from "react";

import {
  errorsAreAboutTheMapping,
  explainingWarnings,
  hasOpenUnitDoubt,
  issueMessage,
  isUnitDoubt,
  loadedAs,
  MEASUREMENT_STRINGS,
  noDataMessages,
  unitDoubtMessage,
  unitIsDefault,
  UNITS_OF,
  writtenRow,
} from "@entities/measurement";
import { type SessionState, useSessionStore } from "@entities/session";
import {
  LOADED_QUANTITIES,
  QUANTITIES,
  type Quantity,
  type Schema,
} from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { plainSubscripts, Subscripted } from "@shared/lib/subscripts";
import { cn } from "@shared/lib/utils";
import { Alert, AlertDescription, AlertTitle } from "@shared/ui/alert";
import { Badge } from "@shared/ui/badge";
import { Button } from "@shared/ui/button";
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
  TableCaption,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@shared/ui/table";

import { valueInUnit } from "../lib/first-value";
import {
  assignColumn,
  chooseUnit,
  failSingleFile,
  loadSingleFile,
  removeSingleFile,
} from "../model/single-file";
import { DropArea, useFileDrop } from "./drop-area";
import { UnitSelect } from "./unit-select";

const IGNORE = "ignore";
const PREVIEW_ROWS = 3;
const ROLES: readonly Schema<"ColumnRole">["role"][] = [
  "temperature",
  ...LOADED_QUANTITIES,
];

const { data: text } = MEASUREMENT_STRINGS;

const roleSymbol = (role: Schema<"ColumnRole">["role"]): string =>
  role === "temperature" ? "T" : SHARED_STRINGS.data.quantities[role].symbol;

const FileIcon = () => (
  <div className="flex size-8 flex-none items-center justify-center rounded-md bg-muted">
    <Table2Icon className="size-4" aria-hidden="true" />
  </div>
);

const columnName = (table: Schema<"ParseResponse">, column: number): string =>
  table.headers?.[column] ?? `${text.single.column} ${String(column + 1)}`;

/** In SI from the server's conversion when its unit is another. */
const firstValue = (
  table: Schema<"ParseResponse">,
  item: Schema<"ColumnRead"> | undefined,
  column: number,
): string => {
  const written = writtenRow(table, 0)?.[column];

  if (item === undefined) {
    return written ?? "";
  }

  return valueInUnit(
    written,
    table.preview_si[0]?.[column],
    item.role,
    item.unit ?? UNITS_OF[item.role][0],
  );
};

const ColumnMapping = ({
  table,
  mapping,
}: {
  table: Schema<"ParseResponse">;
  mapping: readonly Schema<"ColumnRead">[];
}) => {
  const itemOf = (column: number) =>
    mapping.find((item) => item.column === column);

  return (
    <>
      <div className="flex flex-col gap-0.5 pt-1">
        <span className="text-[13px] font-medium">{text.single.mapTitle}</span>
        <span className="text-xs text-muted-foreground">
          {text.single.mapHint}
        </span>
      </div>
      {Array.from({ length: table.column_count }, (_, column) => {
        const name = columnName(table, column);
        const item = itemOf(column);
        const role = item?.role;

        return (
          <div
            key={column}
            className="grid grid-cols-2 items-center gap-2 sm:grid-cols-[minmax(0,1fr)_96px_96px]"
          >
            <div className="col-span-2 min-w-0 sm:col-span-1">
              <div className="truncate font-mono text-[13px] font-medium">
                {name}
              </div>
              <div className="truncate font-mono text-xs text-muted-foreground">
                {firstValue(table, item, column)}
              </div>
            </div>
            <Select
              value={role ?? IGNORE}
              onValueChange={(value) => {
                void assignColumn(
                  column,
                  value === IGNORE
                    ? null
                    : (value as Schema<"ColumnRole">["role"]),
                );
              }}
            >
              <SelectTrigger
                size="sm"
                className="w-full"
                aria-label={`${text.single.columnRole} ${name}`}
              >
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {ROLES.map((option) => (
                  <SelectItem key={option} value={option}>
                    <Subscripted text={roleSymbol(option)} />
                  </SelectItem>
                ))}
                <SelectItem value={IGNORE}>{text.single.ignore}</SelectItem>
              </SelectContent>
            </Select>
            {role === undefined ? (
              <span />
            ) : (
              <UnitSelect
                role={role}
                value={item?.unit ?? UNITS_OF[role][0]}
                label={name}
                assumed={unitIsDefault(item)}
                onChange={(unit) => {
                  void chooseUnit(column, unit);
                }}
              />
            )}
          </div>
        );
      })}
    </>
  );
};

const unitWarningMessage = (
  warning: Schema<"ParseResponse">["warnings"][number],
  mapping: readonly Schema<"ColumnRead">[],
): string => {
  const item = mapping.find(({ column }) => column === warning.column);

  if (item === undefined || !isUnitDoubt(warning.code)) {
    return issueMessage(warning);
  }

  return unitDoubtMessage(
    { code: warning.code, direction: warning.direction },
    item.role,
    item,
  );
};

/** From the session, not the last answer, as this is what a fit would use. */
const ParsedChips = () => {
  const data = useSessionStore((state) => state.data);

  return (
    <div className="flex flex-wrap gap-1.5">
      {QUANTITIES.map((quantity) => {
        const measurement = data[quantity]?.measurement;
        const loaded = loadedAs(quantity, data[quantity]);
        const { symbol } = SHARED_STRINGS.data.quantities[loaded];
        // A fit takes ρ = 1/σ from a σ column, which the chip says.
        const read = loaded === quantity ? "" : ` · ${text.readAsInverse}`;

        return (
          <Badge
            key={quantity}
            variant={measurement === undefined ? "neutral" : "success"}
          >
            <Subscripted
              text={
                measurement === undefined
                  ? `${symbol} · ${text.single.notFound}`
                  : `${symbol} · ${String(measurement.points)} ${text.points}${read}`
              }
            />
          </Badge>
        );
      })}
    </div>
  );
};

const Preview = ({
  table,
  mapping,
}: {
  table: Schema<"ParseResponse">;
  mapping: readonly Schema<"ColumnRead">[];
}) => {
  const roleOf = (column: number) =>
    mapping.find((item) => item.column === column)?.role;
  const columns = Array.from({ length: table.column_count }, (_, c) => c);

  return (
    <div className="overflow-x-auto rounded-lg border">
      <Table className="font-mono text-xs">
        <TableCaption className="mt-0 caption-top p-2 pb-0 text-left font-sans text-xs">
          {text.single.preview}
        </TableCaption>
        <TableHeader>
          <TableRow>
            {columns.map((column) => {
              const role = roleOf(column);
              const name = columnName(table, column);

              return (
                <TableHead
                  key={column}
                  className={cn(
                    "h-auto px-2.5 py-1.5 font-medium",
                    role === undefined && "text-muted-foreground",
                  )}
                >
                  {role === undefined ? name : `${roleSymbol(role)} ← ${name}`}
                </TableHead>
              );
            })}
          </TableRow>
        </TableHeader>
        <TableBody>
          {table.preview.slice(0, PREVIEW_ROWS).map((_, index) => (
            <TableRow key={index}>
              {columns.map((column) => {
                const role = roleOf(column);

                return (
                  <TableCell
                    key={column}
                    className={cn(
                      "px-2.5 py-1.5",
                      role === undefined && "text-muted-foreground",
                    )}
                  >
                    {/* As the file writes it, for the user to compare. */}
                    {writtenRow(table, index)?.[column] ?? ""}
                  </TableCell>
                );
              })}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
};

const Problems = ({
  table,
  usable,
}: {
  table: Schema<"ParseResponse">;
  usable: boolean;
}) => {
  const hasErrors = table.errors.length > 0;

  if (!hasErrors && usable) {
    return null;
  }
  const messages = hasErrors
    ? noDataMessages(table.errors, [])
    : [
        text.single.noQuantity,
        ...explainingWarnings(table.warnings).map(issueMessage),
      ];

  return (
    <Alert variant="destructive">
      <AlertCircleIcon aria-hidden="true" />
      <AlertTitle>
        {errorsAreAboutTheMapping(table.errors)
          ? text.single.errorTitle
          : text.single.fileErrorTitle}
      </AlertTitle>
      <AlertDescription>
        <ul className="m-0 list-none p-0">
          {messages.map((message, index) => (
            <li key={index}>
              <Subscripted text={message} />
            </li>
          ))}
        </ul>
      </AlertDescription>
    </Alert>
  );
};

type SingleFile = NonNullable<SessionState["singleFile"]>;
type Data = SessionState["data"];
type DropTarget = ReturnType<typeof useFileDrop>["dropTarget"];

const loadedTitles = (data: Data): string =>
  QUANTITIES.filter((q) => data[q] !== undefined)
    .map((q) => SHARED_STRINGS.data.quantities[loadedAs(q, data[q])].title)
    .join(", ");

const panelAnnouncement = (file: SingleFile | null, loaded: string): string => {
  if (file?.loading === true) {
    return `${file.name}: ${text.reading}`;
  }

  return file !== null && loaded !== "" ? `${file.name}: ${loaded}` : "";
};

const TableFailure = ({ file }: { file: SingleFile }) => (
  <Alert variant="destructive">
    <AlertCircleIcon aria-hidden="true" />
    <AlertDescription>
      {file.name !== "" && (
        <div className="font-mono break-all">{file.name}</div>
      )}
      {file.failure}
    </AlertDescription>
  </Alert>
);

const TableReading = ({
  name,
  dropTarget,
}: {
  name: string;
  dropTarget: DropTarget;
}) => (
  <div
    data-file-slot="table"
    className="flex items-center gap-3 rounded-lg border px-3 py-2.5"
    {...dropTarget}
  >
    <FileIcon />
    <div className="min-w-0 flex-auto">
      <div className="truncate font-mono text-[13px] font-medium">{name}</div>
      <div className="text-xs text-muted-foreground">{text.reading}</div>
    </div>
    <LoaderCircleIcon
      className="size-4 flex-none animate-spin text-muted-foreground"
      aria-hidden="true"
    />
    <Button
      variant="ghost"
      size="icon-sm"
      aria-label={text.cancel}
      onClick={removeSingleFile}
    >
      <XIcon aria-hidden="true" />
    </Button>
  </div>
);

const TableFileHead = ({
  file,
  table,
  dragging,
  dropTarget,
}: {
  file: SingleFile;
  table: Schema<"ParseResponse">;
  dragging: boolean;
  dropTarget: DropTarget;
}) => (
  <div
    data-file-slot="table"
    className={cn(
      "flex items-center gap-3 rounded-lg border px-3 py-2.5",
      dragging && "border-ring bg-muted",
    )}
    {...dropTarget}
  >
    <FileIcon />
    <div className="min-w-0 flex-auto">
      <div
        className="truncate font-mono text-[13px] font-medium"
        title={file.name}
      >
        {file.name}
      </div>
      <div className="text-xs text-muted-foreground">
        {`${String(table.row_count)} ${text.single.rows} · ${String(table.column_count)} ${text.single.columns}`}
      </div>
    </div>
    <Button
      variant="ghost"
      size="icon-sm"
      aria-label={text.remove}
      onClick={removeSingleFile}
    >
      <XIcon aria-hidden="true" />
    </Button>
  </div>
);

const TableUnitDoubts = ({
  warnings,
  mapping,
  doubted,
  data,
  onConfirm,
}: {
  warnings: Schema<"ParseResponse">["warnings"];
  mapping: readonly Schema<"ColumnRead">[];
  doubted: readonly Quantity[];
  data: Data;
  onConfirm: () => void;
}) => (
  <Alert>
    <TriangleAlertIcon aria-hidden="true" />
    <AlertTitle>{text.checkUnitTitle}</AlertTitle>
    <AlertDescription>
      <ul className="m-0 list-none p-0">
        {warnings.map((warning, index) => (
          <li key={index}>
            <Subscripted text={unitWarningMessage(warning, mapping)} />
          </li>
        ))}
      </ul>
      {/* A size can be right, as ρ above 1 Ω·m in a lightly doped sample. */}
      <Button
        variant="outline"
        size="sm"
        className="mt-2"
        aria-label={plainSubscripts(
          text.confirmUnitOf(
            doubted
              .map(
                (q) =>
                  SHARED_STRINGS.data.quantities[loadedAs(q, data[q])].symbol,
              )
              .join(", "),
          ),
        )}
        onClick={onConfirm}
      >
        {text.confirmUnit}
      </Button>
    </AlertDescription>
  </Alert>
);

const EmptyTable = ({
  file,
  status,
  failure,
  dropTarget,
  handlers,
}: {
  file: SingleFile | null;
  status: ReactNode;
  failure: ReactNode;
  dropTarget: DropTarget;
  handlers: { onFile: (file: File) => void; onSeveralFiles: () => void };
}) => (
  <div className="flex flex-col gap-2.5">
    {status}
    {file?.loading === true ? (
      <TableReading name={file.name} dropTarget={dropTarget} />
    ) : (
      <DropArea
        slotId="table"
        icon={<FileIcon />}
        title={text.single.dropTitle}
        {...handlers}
      />
    )}
    {failure}
  </div>
);

/** The notes under a read table, once the read is settled and gave a quantity. */
const TableNotes = ({
  table,
  file,
  data,
  doubted,
  onConfirm,
}: {
  table: Schema<"ParseResponse">;
  file: SingleFile;
  data: Data;
  doubted: readonly Quantity[];
  onConfirm: () => void;
}) => {
  // Doubts about a unit show as an alert, as a fit from such values is wrong by a factor.
  const unitWarnings = table.warnings.filter(({ code }) => isUnitDoubt(code));
  const otherWarnings = table.warnings.filter(({ code }) => !isUnitDoubt(code));
  const shown = isSettled(file) && isUsable(table);

  return (
    <>
      {shown && unitWarnings.length > 0 && doubted.length > 0 && (
        <TableUnitDoubts
          warnings={unitWarnings}
          mapping={file.mapping}
          doubted={doubted}
          data={data}
          onConfirm={onConfirm}
        />
      )}
      {/* Always there, so that a screen reader reads the confirmation when it comes. */}
      <p
        role="status"
        className="m-0 text-xs text-muted-foreground empty:hidden"
      >
        {shown && QUANTITIES.some((q) => data[q]?.unitConfirmed)
          ? text.unitConfirmed
          : ""}
      </p>
      {shown && otherWarnings.length > 0 && (
        <ul className="m-0 list-none p-0 text-xs text-muted-foreground">
          {otherWarnings.map((warning, index) => (
            <li key={index}>
              <Subscripted text={issueMessage(warning)} />
            </li>
          ))}
        </ul>
      )}
    </>
  );
};

const isUsable = (table: Schema<"ParseResponse">): boolean =>
  QUANTITIES.some((quantity) => table.measurements[quantity] !== undefined);

/** A failed read says so itself, and the last answer no longer applies. */
const isSettled = (file: SingleFile): boolean =>
  !file.loading && file.failure === null;

export const SingleFilePanel = () => {
  const file = useSessionStore((state) => state.singleFile);
  const handlers = {
    onFile: (chosen: File) => {
      void loadSingleFile(chosen);
    },
    onSeveralFiles: () => {
      failSingleFile(text.oneFile);
    },
  };
  const { dragging, dropTarget } = useFileDrop(handlers);
  const table = file?.table ?? null;

  const data = useSessionStore((state) => state.data);
  const confirmUnit = useSessionStore((state) => state.confirmUnit);
  const doubted = QUANTITIES.filter((quantity) =>
    hasOpenUnitDoubt(data[quantity]),
  );
  const status = (
    <div role="status" className="sr-only">
      {panelAnnouncement(file, loadedTitles(data))}
    </div>
  );
  const failure = file?.failure != null && <TableFailure file={file} />;

  if (table === null || file === null) {
    return (
      <EmptyTable
        file={file}
        status={status}
        failure={failure}
        dropTarget={dropTarget}
        handlers={handlers}
      />
    );
  }

  return (
    <div className="flex flex-col gap-2.5">
      {status}
      <TableFileHead
        file={file}
        table={table}
        dragging={dragging}
        dropTarget={dropTarget}
      />
      {table.column_count > 0 && (
        <ColumnMapping table={table} mapping={file.mapping} />
      )}
      {failure}
      {isSettled(file) && <Problems table={table} usable={isUsable(table)} />}
      <ParsedChips />
      {table.preview.length > 0 && (
        <Preview table={table} mapping={file.mapping} />
      )}
      <TableNotes
        table={table}
        file={file}
        data={data}
        doubted={doubted}
        onConfirm={() => {
          for (const quantity of doubted) {
            confirmUnit(quantity);
          }
        }}
      />
    </div>
  );
};
