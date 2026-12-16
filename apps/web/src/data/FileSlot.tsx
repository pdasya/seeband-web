import {
  AlertCircleIcon,
  LoaderCircleIcon,
  TriangleAlertIcon,
  XIcon,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { Role } from "@/data/columnChoice";
import { DropArea, useFileDrop } from "@/data/DropArea";
import { slotCheck } from "@/data/firstRowCheck";
import { SlotColumns } from "@/data/SlotColumns";
import { UnitSelect } from "@/data/UnitSelect";
import { unitDoubtMessage, unitIsDefault, unitOf } from "@/data/units";
import { useFileUpload, type UploadState } from "@/data/useFileUpload";
import { cn } from "@/lib/utils";
import { isLegacyDpb } from "@/model/guessRun";
import {
  hasOpenUnitDoubt,
  loadedAs,
  useSessionStore,
  type LoadedQuantity,
  type Quantity,
  type SessionData,
} from "@/session/store";
import { withDecimalComma } from "@/lib/numbers";
import { STRINGS } from "@/strings";
import { plainSubscripts, Subscripted } from "@/lib/subscripts";

const TEMPERATURE_FORMAT = new Intl.NumberFormat("en", {
  maximumFractionDigits: 1,
  useGrouping: false,
});

function Symbol({ children, filled }: { children: string; filled: boolean }) {
  return (
    <div
      className={cn(
        "flex size-7 flex-none items-center justify-center rounded-md font-mono text-xs font-medium",
        filled ? "bg-muted" : "border bg-background",
      )}
    >
      <Subscripted text={children} />
    </div>
  );
}

function fileSummary(quantity: Quantity, entry: SessionData): string {
  const { data } = STRINGS;
  const { measurement } = entry;
  const loaded = loadedAs(quantity, entry);
  const low = withDecimalComma(
    TEMPERATURE_FORMAT.format(measurement.min_temperature_k),
  );
  const high = withDecimalComma(
    TEMPERATURE_FORMAT.format(measurement.max_temperature_k),
  );
  const unit = data.quantities[loaded].unit;
  // A fit takes ρ = 1/σ from a σ file, which the card says beside what was loaded.
  const read = loaded === quantity ? unit : `${unit} · ${data.readAsInverse}`;
  return `${String(measurement.points)} ${data.points} · ${low}–${high} K · ${read}`;
}

/**
 * Whether the ρ slot reads its next file as σ, which the server turns into ρ = 1/σ: a small ρ | σ
 * switch in the slot's foot, so the tops of the three slots stay level.
 */
function ReadAs({
  value,
  onChange,
}: {
  value: LoadedQuantity;
  onChange: (value: LoadedQuantity) => void;
}) {
  const { data: text } = STRINGS;
  return (
    <ToggleGroup
      type="single"
      size="sm"
      aria-label={text.readAsLabel}
      value={value}
      onValueChange={(next) => {
        // Pressing the chosen one would otherwise leave nothing chosen.
        if (next !== "") onChange(next as LoadedQuantity);
      }}
      className="gap-0.5 rounded-md bg-muted p-0.5"
    >
      {(["resistivity", "conductivity"] as const).map((option) => (
        <ToggleGroupItem
          key={option}
          value={option}
          aria-label={text.quantities[option].title}
          className="h-6 min-w-7 px-1.5 font-mono text-xs text-zinc-600 hover:bg-transparent hover:text-foreground aria-checked:bg-background aria-checked:text-foreground aria-checked:shadow-sm data-[spacing=0]:rounded-sm data-[spacing=0]:first:rounded-sm data-[spacing=0]:last:rounded-sm data-[state=on]:bg-background data-[state=on]:text-foreground data-[state=on]:shadow-sm"
        >
          {text.quantities[option].symbol}
        </ToggleGroupItem>
      ))}
    </ToggleGroup>
  );
}

/** T and what was loaded, in the order the card shows their units. */
function cardRoles(quantity: Quantity, entry: SessionData) {
  return ["temperature", loadedAs(quantity, entry)] as const;
}

function FileName({ children }: { children: string }) {
  // It is cut short in the card, so the full name is in its tooltip.
  return (
    <div className="truncate font-mono text-xs font-medium" title={children}>
      {children}
    </div>
  );
}

function dataName({ source }: SessionData): string {
  return source.kind === "file" ? source.name : STRINGS.data.demoSource;
}

/** One quantity's file: a place to drop or choose it, then its card. */
export function FileSlot({ quantity }: { quantity: Quantity }) {
  const { data: text } = STRINGS;
  const data = useSessionStore((state) => state.data[quantity]);
  const confirmUnit = useSessionStore((state) => state.confirmUnit);
  const flipSign = useSessionStore((state) => state.flipSign);
  // The last start estimate found R_H against the carrier type of the S still on screen.
  const signConflict = useSessionStore((state) => {
    const seen = state.hallSignConflict;
    return quantity === "hall" &&
      seen !== null &&
      !isLegacyDpb(state.selection) &&
      seen.seebeck === state.data.seebeck?.measurement &&
      seen.hallTemperatures === state.data.hall?.measurement.temperature_k
      ? seen.code
      : null;
  });
  // Only ρ has another quantity a file can hold in its place.
  const [readAs, setReadAs] = useState<LoadedQuantity>(quantity);
  // A loaded file's header can say otherwise than the switch did, so the next file is read as
  // what the card shows, not as a switch that is hidden while a file is loaded.
  const shown = data === undefined ? null : loadedAs(quantity, data);
  if (shown !== null && shown !== readAs) {
    setReadAs(shown);
  }
  const names =
    text.quantities[data === undefined ? readAs : loadedAs(quantity, data)];
  const {
    state,
    upload,
    chooseRole,
    chooseColumnUnit,
    retryChoice,
    changeUnit,
    remove,
    fail,
  } = useFileUpload(quantity, readAs);
  const input = useRef<HTMLInputElement>(null);
  const removeButton = useRef<HTMLButtonElement>(null);
  const firstSelect = useRef<HTMLButtonElement>(null);
  // The element with focus goes away when a slot changes, so it comes back to the slot's control.
  // It holds the slot as it was when the change began. A render can come before the change does,
  // as an update of the store may be drawn before the slot's own state, and focus must not move
  // in it: the control that has focus is still there, and goes only with the change.
  const keepFocus = useRef<{
    state: UploadState;
    data: SessionData | undefined;
  } | null>(null);
  const keepFocusIf = (changing: boolean) => {
    keepFocus.current = changing ? { state, data } : null;
  };
  // A unit select waits while the file is read again, which takes focus from it, so it comes back.
  const unitSelects = useRef<Partial<Record<Role, HTMLButtonElement | null>>>(
    {},
  );
  const unitFocus = useRef<Role | null>(null);
  const rereading = state.status === "idle" && state.rereading === true;

  useEffect(() => {
    // A file on its way, or a choice the server is reading, has not settled yet.
    const settling =
      state.status === "loading" ||
      (state.status === "choose" && state.applying);
    const before = keepFocus.current;
    const changed =
      before !== null && (before.state !== state || before.data !== data);
    if (changed && !settling) {
      keepFocus.current = null;
      (input.current ?? firstSelect.current ?? removeButton.current)?.focus();
    }
    if (unitFocus.current !== null && !rereading) {
      unitSelects.current[unitFocus.current]?.focus();
      unitFocus.current = null;
    }
  });

  const handlers = {
    onFile: (file: File) => {
      keepFocusIf(true);
      void upload(file);
    },
    onSeveralFiles: () => {
      fail(text.oneFile);
    },
  };
  const onRemove = () => {
    keepFocusIf(true);
    remove();
  };
  const { dragging, dropTarget: drop } = useFileDrop(handlers);
  const dropTarget = { "data-file-slot": quantity, ...drop };
  const dropping = dragging && "border-ring bg-muted";

  // Always there, as a screen reader may not read out a live region that arrives filled.
  let announcement = "";
  if (state.status === "loading") {
    announcement = `${state.name}: ${text.reading}`;
  } else if (state.status === "choose") {
    announcement = `${state.name}: ${text.noHeaderQuestion}`;
  } else if (state.status === "idle" && state.rereading === true) {
    announcement = `${names.title}: ${text.reading}`;
  } else if (data !== undefined) {
    announcement = `${names.title}: ${dataName(data)}, ${fileSummary(quantity, data)}`;
  }
  const status = (
    <div role="status" className="sr-only">
      {announcement}
    </div>
  );

  if (state.status === "loading") {
    return (
      <>
        {status}
        <div
          className={cn(
            "flex items-center gap-3 rounded-lg border px-3 py-2.5",
            dropping,
          )}
          {...dropTarget}
        >
          <Symbol filled>{names.symbol}</Symbol>
          <div className="min-w-0 flex-auto">
            <FileName>{state.name}</FileName>
            <div className="text-xs text-muted-foreground">{text.reading}</div>
          </div>
          <LoaderCircleIcon
            className="size-4 flex-none animate-spin text-muted-foreground"
            aria-hidden="true"
          />
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label={plainSubscripts(`${text.cancel} ${names.symbol}`)}
            onClick={onRemove}
          >
            <XIcon aria-hidden="true" />
          </Button>
        </div>
      </>
    );
  }

  if (state.status === "choose") {
    return (
      <div className="flex flex-col gap-1.5">
        {status}
        <div
          className="flex flex-col gap-2.5 rounded-lg border px-3 py-2.5"
          data-file-slot={quantity}
        >
          <div className="flex items-center gap-3">
            <Symbol filled={false}>{names.symbol}</Symbol>
            <div className="min-w-0 flex-auto">
              <FileName>{state.name}</FileName>
              <div className="text-xs text-muted-foreground">
                {text.tableSize(state.rows, state.columns)}
              </div>
            </div>
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label={text.removeFileOf(names.title)}
              onClick={onRemove}
            >
              <XIcon aria-hidden="true" />
            </Button>
          </div>
          <SlotColumns
            expected={readAs}
            choice={state}
            firstSelect={firstSelect}
            // A choice that reads the file may take this card away, so focus comes back.
            onRole={(column, role) => {
              keepFocusIf(chooseRole(column, role));
            }}
            onUnit={(column, unit) => {
              keepFocusIf(chooseColumnUnit(column, unit));
            }}
            onRetry={() => {
              keepFocusIf(retryChoice());
            }}
          />
        </div>
      </div>
    );
  }

  if (data !== undefined) {
    const check = slotCheck(quantity, data);
    const { measurement } = data;
    return (
      <div className="flex flex-col gap-1.5">
        {status}
        <div
          className={cn(
            "flex min-h-[132px] flex-1 flex-col gap-2 rounded-lg border bg-background p-2.5",
            check?.unusual === true && "border-orange-400",
            dropping,
          )}
          {...dropTarget}
        >
          <div className="flex items-start gap-2">
            <Symbol filled>{names.symbol}</Symbol>
            <div className="min-w-0 flex-auto">
              <FileName>{dataName(data)}</FileName>
              <div className="text-[11px] text-muted-foreground">
                {text.slotSummary(
                  measurement.points,
                  withDecimalComma(
                    TEMPERATURE_FORMAT.format(measurement.min_temperature_k),
                  ),
                  withDecimalComma(
                    TEMPERATURE_FORMAT.format(measurement.max_temperature_k),
                  ),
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
          {/* Demo data come in SI, and have no file to read again. */}
          {data.readAs !== undefined && (
            <div className="grid grid-cols-2 gap-1.5">
              {cardRoles(quantity, data).map((role) => (
                <UnitSelect
                  key={role}
                  ref={(select) => {
                    unitSelects.current[role] = select;
                  }}
                  role={role}
                  prefix={`${role === "temperature" ? "T" : plainSubscripts(names.symbol)} ·`}
                  value={unitOf(data.readAs, role)}
                  assumed={unitIsDefault(
                    data.readAs?.find((item) => item.role === role),
                  )}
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
                    unitFocus.current = role;
                    void changeUnit(role, unit);
                  }}
                />
              ))}
            </div>
          )}
          {/* Polite, so that a unit change that makes a value look wrong is read out. */}
          <p
            aria-live="polite"
            className={cn(
              "m-0 mt-auto font-mono text-[11px] break-words",
              check?.unusual === true
                ? "text-orange-800"
                : "text-muted-foreground",
            )}
          >
            <Subscripted text={check?.line ?? ""} />
          </p>
          {(data.signFlipped === true || signConflict !== null) && (
            <div
              role="status"
              className="mt-2 flex flex-wrap items-center gap-2 text-xs"
            >
              <p
                className={cn(
                  "m-0",
                  data.signFlipped === true
                    ? "text-muted-foreground"
                    : "text-orange-800",
                )}
              >
                <Subscripted
                  text={
                    data.signFlipped === true
                      ? text.signFlipped
                      : text.hallSignNotice(
                          signConflict === "hall_positive_on_n",
                        )
                  }
                />
              </p>
              <Button
                variant="outline"
                size="sm"
                aria-label={
                  data.signFlipped === true
                    ? text.undoFlipLabel
                    : text.flipSignLabel
                }
                onClick={() => {
                  flipSign(quantity);
                }}
              >
                {data.signFlipped === true ? text.undoFlip : text.flipSign}
              </Button>
            </div>
          )}
        </div>
        {hasOpenUnitDoubt(data) && data.unitDoubts !== undefined && (
          <Alert>
            <TriangleAlertIcon aria-hidden="true" />
            <AlertTitle>{text.checkUnitTitle}</AlertTitle>
            <AlertDescription>
              <ul className="m-0 list-none p-0">
                {data.unitDoubts.map((doubt) => (
                  <li key={doubt.code}>
                    <Subscripted
                      text={unitDoubtMessage(
                        doubt,
                        loadedAs(quantity, data),
                        data.readAs?.find(
                          ({ role }) => role === loadedAs(quantity, data),
                        ),
                      )}
                    />
                  </li>
                ))}
              </ul>
              {/* A size can be right, as ρ above 1 Ω·m in a lightly doped sample. */}
              <Button
                variant="outline"
                size="sm"
                className="mt-2"
                aria-label={plainSubscripts(text.confirmUnitOf(names.symbol))}
                onClick={() => {
                  confirmUnit(quantity);
                }}
              >
                {text.confirmUnit}
              </Button>
            </AlertDescription>
          </Alert>
        )}
        {/* Always there, so that a screen reader reads the confirmation when it comes. */}
        <p
          role="status"
          className="m-0 text-xs text-muted-foreground empty:hidden"
        >
          {data.unitConfirmed === true ? text.unitConfirmed : ""}
        </p>
        {state.status === "idle" &&
          state.failures !== undefined &&
          state.failures.length > 0 && (
            <Alert variant="destructive">
              <AlertCircleIcon aria-hidden="true" />
              <AlertDescription>
                <ul className="m-0 list-none p-0">
                  {state.failures.map((failure, index) => (
                    <li key={index}>
                      <Subscripted text={failure} />
                    </li>
                  ))}
                </ul>
              </AlertDescription>
            </Alert>
          )}
        {state.status === "idle" && state.warnings.length > 0 && (
          <ul className="m-0 list-none p-0 text-xs text-muted-foreground">
            {state.warnings.map((warning, index) => (
              <li key={index}>
                <Subscripted text={warning} />
              </li>
            ))}
          </ul>
        )}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-1.5">
      {status}
      <DropArea
        tall
        slotId={quantity}
        icon={<Symbol filled={false}>{names.symbol}</Symbol>}
        title={names.title}
        inputRef={input}
        footer={
          quantity === "resistivity" ? (
            <ReadAs value={readAs} onChange={setReadAs} />
          ) : undefined
        }
        {...handlers}
      />
      {state.status === "failed" && (
        <Alert variant="destructive">
          <AlertCircleIcon aria-hidden="true" />
          <AlertDescription>
            {state.name !== "" && (
              <div className="font-mono break-all">{state.name}</div>
            )}
            <ul className="m-0 list-none p-0">
              {state.errors.map((error, index) => (
                <li key={index}>
                  <Subscripted text={error} />
                </li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      )}
    </div>
  );
}
