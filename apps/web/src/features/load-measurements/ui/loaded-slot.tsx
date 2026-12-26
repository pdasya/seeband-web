import { XIcon } from "lucide-react";
import type { ReactNode, RefObject } from "react";

import {
  hasOpenUnitDoubt,
  MEASUREMENT_STRINGS,
  type Role,
  type SessionData,
  slotCheck,
  type Unit,
  unitIsDefault,
  unitOf,
} from "@entities/measurement";
import type { Quantity } from "@shared/api";
import { plainSubscripts, Subscripted } from "@shared/lib/subscripts";
import { cn } from "@shared/lib/utils";
import { Button } from "@shared/ui/button";

import type { hallSignConflictOf } from "../lib/slot-status";
import type { UploadState } from "../model/use-file-upload";
import {
  dataName,
  FailureAlert,
  FileName,
  SignNotice,
  Symbol,
  temperatureText,
  UnitDoubts,
} from "./slot-parts";
import { UnitSelect } from "./unit-select";

const { data: text } = MEASUREMENT_STRINGS;

interface Names {
  symbol: string;
  title: string;
}
type UnitSelects = Partial<Record<Role, HTMLButtonElement | null>>;

const CardUnits = ({
  roles,
  data,
  names,
  rereading,
  unitSelects,
  onUnit,
}: {
  roles: readonly Role[];
  data: SessionData;
  names: Names;
  rereading: boolean;
  unitSelects: RefObject<UnitSelects>;
  onUnit: (role: Role, unit: Unit) => void;
}) => (
  <div className="grid grid-cols-2 gap-1.5">
    {roles.map((role) => (
      <UnitSelect
        key={role}
        ref={(select) => {
          unitSelects.current[role] = select;
        }}
        role={role}
        prefix={`${role === "temperature" ? "T" : plainSubscripts(names.symbol)} ·`}
        value={unitOf(data.readAs, role)}
        assumed={unitIsDefault(data.readAs?.find((item) => item.role === role))}
        disabled={rereading}
        label={
          role === "temperature"
            ? `${text.temperature}, ${names.title}`
            : names.title
        }
        ariaLabel={
          role === "temperature"
            ? text.temperatureUnitOf(names.title)
            : text.quantityUnitOf(names.title)
        }
        onChange={(unit) => {
          onUnit(role, unit);
        }}
      />
    ))}
  </div>
);

const CardHead = ({
  data,
  names,
  removeButton,
  onRemove,
}: {
  data: SessionData;
  names: Names;
  removeButton: RefObject<HTMLButtonElement | null>;
  onRemove: () => void;
}) => (
  <div className="flex items-start gap-2">
    <Symbol filled>{names.symbol}</Symbol>
    <div className="min-w-0 flex-auto">
      <FileName>{dataName(data)}</FileName>
      <div className="text-[11px] text-muted-foreground">
        {text.slotSummary(
          data.measurement.points,
          temperatureText(data.measurement.min_temperature_k),
          temperatureText(data.measurement.max_temperature_k),
        )}
      </div>
    </div>
    <Button
      ref={removeButton}
      variant="ghost"
      size="icon"
      className="size-6 [&_svg]:size-3.5"
      aria-label={text.removeFileOf(names.title)}
      onClick={onRemove}
    >
      <XIcon aria-hidden="true" />
    </Button>
  </div>
);

export interface LoadedSlotProps {
  quantity: Quantity;
  data: SessionData;
  roles: readonly Role[];
  names: Names;
  status: ReactNode;
  state: UploadState;
  dropTarget: Record<string, unknown>;
  dropping: string | false;
  signConflict: ReturnType<typeof hallSignConflictOf>;
  rereading: boolean;
  removeButton: RefObject<HTMLButtonElement | null>;
  unitSelects: RefObject<UnitSelects>;
  onRemove: () => void;
  onUnit: (role: Role, unit: Unit) => void;
  onFlip: () => void;
  onConfirm: () => void;
}

const IdleNotes = ({ state }: { state: UploadState }) =>
  state.status !== "idle" ? null : (
    <>
      {state.failures !== undefined && state.failures.length > 0 && (
        <FailureAlert messages={state.failures} />
      )}
      {state.warnings.length > 0 && (
        <ul className="m-0 list-none p-0 text-xs text-muted-foreground">
          {state.warnings.map((warning, index) => (
            <li key={index}>
              <Subscripted text={warning} />
            </li>
          ))}
        </ul>
      )}
    </>
  );

export const LoadedSlot = ({
  quantity,
  data,
  roles,
  names,
  status,
  state,
  dropTarget,
  dropping,
  signConflict,
  rereading,
  removeButton,
  unitSelects,
  onRemove,
  onUnit,
  onFlip,
  onConfirm,
}: LoadedSlotProps) => {
  return (
    <div className="flex flex-col gap-1.5">
      {status}
      <LoadedCard
        quantity={quantity}
        data={data}
        roles={roles}
        names={names}
        dropTarget={dropTarget}
        dropping={dropping}
        signConflict={signConflict}
        rereading={rereading}
        removeButton={removeButton}
        unitSelects={unitSelects}
        onRemove={onRemove}
        onUnit={onUnit}
        onFlip={onFlip}
      />
      {hasOpenUnitDoubt(data) && data.unitDoubts !== undefined && (
        <UnitDoubts
          quantity={quantity}
          data={data}
          symbol={names.symbol}
          onConfirm={onConfirm}
        />
      )}
      {/* Always there, so that a screen reader reads the confirmation when it comes. */}
      <p
        role="status"
        className="m-0 text-xs text-muted-foreground empty:hidden"
      >
        {data.unitConfirmed === true ? text.unitConfirmed : ""}
      </p>
      <IdleNotes state={state} />
    </div>
  );
};

const LoadedCard = ({
  quantity,
  data,
  roles,
  names,
  dropTarget,
  dropping,
  signConflict,
  rereading,
  removeButton,
  unitSelects,
  onRemove,
  onUnit,
  onFlip,
}: Omit<LoadedSlotProps, "status" | "state" | "onConfirm">) => {
  const check = slotCheck(quantity, data);
  const unusual = check?.unusual === true;

  return (
    <div
      className={cn(
        "flex min-h-[132px] flex-1 flex-col gap-2 rounded-lg border bg-background p-2.5",
        unusual && "border-orange-400",
        dropping,
      )}
      {...dropTarget}
    >
      <CardHead
        data={data}
        names={names}
        removeButton={removeButton}
        onRemove={onRemove}
      />
      {/* Demo data come in SI, and have no file to read again. */}
      {data.readAs !== undefined && (
        <CardUnits
          roles={roles}
          data={data}
          names={names}
          rereading={rereading}
          unitSelects={unitSelects}
          onUnit={onUnit}
        />
      )}
      {/* Polite, so that a unit change that makes a value look wrong is read out. */}
      <p
        aria-live="polite"
        className={cn(
          "m-0 mt-auto font-mono text-[11px] break-words",
          unusual ? "text-warning-badge-foreground" : "text-muted-foreground",
        )}
      >
        <Subscripted text={check?.line ?? ""} />
      </p>
      {(data.signFlipped === true || signConflict !== null) && (
        <SignNotice
          flipped={data.signFlipped === true}
          hallPositiveOnN={signConflict === "hall_positive_on_n"}
          onFlip={onFlip}
        />
      )}
    </div>
  );
};
