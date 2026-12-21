import { AlertCircleIcon } from "lucide-react";
import type { Ref } from "react";

import {
  chosenQuantity,
  MEASUREMENT_STRINGS,
  type Role,
  type Unit,
  UNITS_OF,
} from "@entities/measurement";
import { LOADED_QUANTITIES, type LoadedQuantity } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { Subscripted } from "@shared/lib/subscripts";
import { Alert, AlertDescription } from "@shared/ui/alert";
import { Button } from "@shared/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@shared/ui/select";

import type { ColumnChoice } from "../model/use-file-upload";
import { UnitSelect } from "./unit-select";

const { data: text } = MEASUREMENT_STRINGS;
const IGNORE = "ignore";
const ROLES: readonly Role[] = ["temperature", ...LOADED_QUANTITIES];

const roleSymbol = (role: Role): string =>
  role === "temperature" ? "T" : SHARED_STRINGS.data.quantities[role].symbol;

const ColumnRow = ({
  choice,
  column,
  selectRef,
  onRole,
  onUnit,
}: {
  choice: ColumnChoice;
  column: number;
  selectRef: Ref<HTMLButtonElement> | undefined;
  onRole: (column: number, role: Role | null) => void;
  onUnit: (column: number, unit: Unit) => void;
}) => {
  const role = choice.roles[column] ?? null;
  const name = `${text.single.column} ${String(column + 1)}`;

  return (
    <div className="flex flex-col gap-1">
      <div className="flex min-w-0 items-baseline gap-2">
        <span className="flex-none font-mono text-[13px] font-medium">
          {name}
        </span>
        <span className="truncate font-mono text-xs text-muted-foreground">
          {choice.firstRow[column] ?? ""}
        </span>
      </div>
      <div className="grid grid-cols-2 gap-2">
        <Select
          disabled={choice.applying}
          value={role ?? IGNORE}
          onValueChange={(value) => {
            onRole(column, value === IGNORE ? null : (value as Role));
          }}
        >
          <SelectTrigger
            ref={selectRef}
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
        {/* A quantity's unit is chosen on the loaded file, as choosing it loads the file. */}
        {role !== "temperature" ? (
          <span />
        ) : (
          <UnitSelect
            role={role}
            value={choice.units[column] ?? UNITS_OF[role][0]}
            label={name}
            // A file with no header names no unit, so SI is assumed until one is chosen.
            assumed={choice.units[column] == null}
            disabled={choice.applying}
            onChange={(unit) => {
              onUnit(column, unit);
            }}
          />
        )}
      </div>
    </div>
  );
};

const ColumnProblems = ({
  choice,
  retry,
  onRetry,
}: {
  choice: ColumnChoice;
  retry: boolean;
  onRetry: () => void;
}) => (
  <Alert variant="destructive">
    <AlertCircleIcon aria-hidden="true" />
    <AlertDescription>
      <ul className="m-0 list-none p-0">
        {choice.problems.map((problem, index) => (
          <li key={index}>
            <Subscripted text={problem} />
          </li>
        ))}
      </ul>
      {/* A full slot emptied, or a lost connection back, leaves nothing to choose anew. */}
      {retry && (
        <Button
          variant="outline"
          size="sm"
          className="mt-2"
          disabled={choice.applying}
          onClick={onRetry}
        >
          {text.tryAgain}
        </Button>
      )}
    </AlertDescription>
  </Alert>
);

export const SlotColumns = ({
  expected,
  choice,
  firstSelect,
  onRole,
  onUnit,
  onRetry,
}: {
  expected: LoadedQuantity;
  choice: ColumnChoice;
  firstSelect: Ref<HTMLButtonElement>;
  onRole: (column: number, role: Role | null) => void;
  onUnit: (column: number, unit: Unit) => void;
  onRetry: () => void;
}) => {
  const target = chosenQuantity(choice.roles);
  const named =
    choice.named === null ? null : SHARED_STRINGS.data.quantities[choice.named];
  // The column a user decides on first: the second, or the first with nothing chosen.
  const focusColumn = choice.roles.findIndex(
    (role, column) => column > 0 && (role === null || column === 1),
  );

  return (
    <div className="flex flex-col gap-2">
      <p className="m-0 text-xs">
        {choice.mismatch ? text.headerMismatchQuestion : text.noHeaderQuestion}
      </p>
      {choice.belowZero !== null && (
        <p className="m-0 text-xs text-muted-foreground">
          {choice.belowZero === "resistivity"
            ? text.belowZeroForRho
            : text.belowZeroForSigma}
        </p>
      )}
      {named !== null && (
        <p className="m-0 text-xs text-muted-foreground">
          {text.nameSuggests(named.title)}
        </p>
      )}
      {Array.from({ length: choice.columns }, (_, column) => (
        <ColumnRow
          key={column}
          choice={choice}
          column={column}
          selectRef={column === focusColumn ? firstSelect : undefined}
          onRole={onRole}
          onUnit={onUnit}
        />
      ))}
      {choice.problems.length > 0 && (
        <ColumnProblems
          choice={choice}
          retry={target !== null}
          onRetry={onRetry}
        />
      )}
      {target === null && (
        <p className="m-0 text-xs text-muted-foreground">
          {text.chooseColumns(SHARED_STRINGS.data.quantities[expected].symbol)}
        </p>
      )}
    </div>
  );
};
