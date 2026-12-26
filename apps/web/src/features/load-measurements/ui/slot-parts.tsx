import { AlertCircleIcon, TriangleAlertIcon } from "lucide-react";

import {
  loadedAs,
  MEASUREMENT_STRINGS,
  type SessionData,
  unitDoubtMessage,
} from "@entities/measurement";
import type { LoadedQuantity, Quantity } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { withDecimalComma } from "@shared/lib/numbers";
import { plainSubscripts, Subscripted } from "@shared/lib/subscripts";
import { cn } from "@shared/lib/utils";
import { Alert, AlertDescription, AlertTitle } from "@shared/ui/alert";
import { Button } from "@shared/ui/button";
import { ToggleGroup, ToggleGroupItem } from "@shared/ui/toggle-group";

import type { hallSignConflictOf } from "../lib/slot-status";

type SignConflictCode = NonNullable<ReturnType<typeof hallSignConflictOf>>;

const { data: text } = MEASUREMENT_STRINGS;

const TEMPERATURE_FORMAT = new Intl.NumberFormat("en", {
  maximumFractionDigits: 1,
  useGrouping: false,
});

export const temperatureText = (kelvin: number): string =>
  withDecimalComma(TEMPERATURE_FORMAT.format(kelvin));

export const Symbol = ({
  children,
  filled,
}: {
  children: string;
  filled: boolean;
}) => (
  <div
    className={cn(
      "flex size-7 flex-none items-center justify-center rounded-md font-mono text-xs font-medium",
      filled ? "bg-muted" : "border bg-background",
    )}
  >
    <Subscripted text={children} />
  </div>
);

export const fileSummary = (quantity: Quantity, entry: SessionData): string => {
  const { measurement } = entry;
  const loaded = loadedAs(quantity, entry);
  const low = temperatureText(measurement.min_temperature_k);
  const high = temperatureText(measurement.max_temperature_k);
  const unit = SHARED_STRINGS.data.quantities[loaded].unit;
  // A fit takes ρ = 1/σ from a σ file, which the card says beside what was loaded.
  const read = loaded === quantity ? unit : `${unit} · ${text.readAsInverse}`;

  return `${String(measurement.points)} ${text.points} · ${low}–${high} K · ${read}`;
};

/** In the slot's foot, so the tops of the three slots stay level. */
export const ReadAs = ({
  value,
  onChange,
}: {
  value: LoadedQuantity;
  onChange: (value: LoadedQuantity) => void;
}) => (
  <ToggleGroup
    type="single"
    size="sm"
    aria-label={text.readAsLabel}
    value={value}
    onValueChange={(next) => {
      // Pressing the chosen one would otherwise leave nothing chosen.
      if (next !== "") {
        onChange(next as LoadedQuantity);
      }
    }}
    className="gap-0.5 rounded-md bg-muted p-0.5"
  >
    {(["resistivity", "conductivity"] as const).map((option) => (
      <ToggleGroupItem
        key={option}
        value={option}
        aria-label={SHARED_STRINGS.data.quantities[option].title}
        className="h-6 min-w-7 px-1.5 font-mono text-xs text-zinc-600 hover:bg-transparent hover:text-foreground aria-checked:bg-background aria-checked:text-foreground aria-checked:shadow-sm data-[spacing=0]:rounded-sm data-[spacing=0]:first:rounded-sm data-[spacing=0]:last:rounded-sm data-[state=on]:bg-background data-[state=on]:text-foreground data-[state=on]:shadow-sm"
      >
        {SHARED_STRINGS.data.quantities[option].symbol}
      </ToggleGroupItem>
    ))}
  </ToggleGroup>
);

export const FileName = ({ children }: { children: string }) => (
  <div className="truncate font-mono text-xs font-medium" title={children}>
    {children}
  </div>
);

export const dataName = ({ source }: SessionData): string =>
  source.kind === "file" ? source.name : text.demoSource;

const MessageList = ({ messages }: { messages: readonly string[] }) => (
  <ul className="m-0 list-none p-0">
    {messages.map((message, index) => (
      <li key={index}>
        <Subscripted text={message} />
      </li>
    ))}
  </ul>
);

const signNoticeText = (conflict: SignConflictCode | null): string => {
  switch (conflict) {
    case "fit_negative_on_positive":
      return text.hallSignFitNotice(true);
    case "fit_positive_on_negative":
      return text.hallSignFitNotice(false);
    default:
      return text.hallSignNotice(conflict === "hall_positive_on_n");
  }
};

export const SignNotice = ({
  flipped,
  conflict,
  onFlip,
}: {
  flipped: boolean;
  conflict: SignConflictCode | null;
  onFlip: () => void;
}) => (
  <div role="status" className="mt-2 flex flex-wrap items-center gap-2 text-xs">
    <p
      className={cn(
        "m-0",
        flipped ? "text-muted-foreground" : "text-warning-badge-foreground",
      )}
    >
      <Subscripted
        text={flipped ? text.signFlipped : signNoticeText(conflict)}
      />
    </p>
    <Button
      variant="outline"
      size="sm"
      aria-label={flipped ? text.undoFlipLabel : text.flipSignLabel}
      onClick={onFlip}
    >
      {flipped ? text.undoFlip : text.flipSign}
    </Button>
  </div>
);

export const UnitDoubts = ({
  quantity,
  data,
  symbol,
  onConfirm,
}: {
  quantity: Quantity;
  data: SessionData;
  symbol: string;
  onConfirm: () => void;
}) => (
  <Alert>
    <TriangleAlertIcon aria-hidden="true" />
    <AlertTitle>{text.checkUnitTitle}</AlertTitle>
    <AlertDescription>
      <ul className="m-0 list-none p-0">
        {(data.unitDoubts ?? []).map((doubt) => (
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
        aria-label={plainSubscripts(text.confirmUnitOf(symbol))}
        onClick={onConfirm}
      >
        {text.confirmUnit}
      </Button>
    </AlertDescription>
  </Alert>
);

export const FailureAlert = ({
  name,
  messages,
}: {
  name?: string;
  messages: readonly string[];
}) => (
  <Alert variant="destructive">
    <AlertCircleIcon aria-hidden="true" />
    <AlertDescription>
      {name !== undefined && name !== "" && (
        <div className="font-mono break-all">{name}</div>
      )}
      <MessageList messages={messages} />
    </AlertDescription>
  </Alert>
);
