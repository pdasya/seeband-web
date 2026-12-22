import { InfoIcon, LockIcon, LockOpenIcon } from "lucide-react";
import { type KeyboardEvent, useId, useState } from "react";

import {
  bandType,
  coreToDisplay,
  displayToCore,
  entryRange,
  FIT_MODEL_STRINGS,
  isShownValue,
  parameterHint,
  parameterSymbol,
  shownValue,
  sliderStep,
  steppedDisplayValue,
  tidy,
  typedDisplayValue,
} from "@entities/fit-model";
import type { Schema } from "@shared/api";
import { formatNumber } from "@shared/lib/numbers";
import { plainSubscripts, Subscripted } from "@shared/lib/subscripts";
import { cn } from "@shared/lib/utils";
import { Badge } from "@shared/ui/badge";
import { Input } from "@shared/ui/input";
import { Slider } from "@shared/ui/slider";
import { Toggle } from "@shared/ui/toggle";
import { Tooltip, TooltipContent, TooltipTrigger } from "@shared/ui/tooltip";

const { parameters: text } = FIT_MODEL_STRINGS;

// Arrows move by one step, Page keys by ten, and so do Shift and an arrow, as in the slider itself.
const KEY_STEPS: Readonly<Record<string, number>> = {
  ArrowRight: 1,
  ArrowUp: 1,
  ArrowLeft: -1,
  ArrowDown: -1,
  PageUp: 10,
  PageDown: -10,
};

type Parameter = Schema<"ParameterResponse">;
type Held = { value: boolean; onChange: (held: boolean) => void } | undefined;

const useParameterDraft = ({
  parameter,
  displayed,
  onChange,
}: {
  parameter: Parameter;
  displayed: number;
  onChange: (value: number) => void;
}) => {
  const [draft, setDraft] = useState<string | null>(null);
  const [invalid, setInvalid] = useState(false);
  const [hintOpen, setHintOpen] = useState(false);
  // A value moved from elsewhere, such as by a fit, ends what was being typed.
  const [typedOver, setTypedOver] = useState(displayed);

  if (typedOver !== displayed) {
    setTypedOver(displayed);
    setDraft(null);
    setInvalid(false);
  }

  const commitDraft = () => {
    if (draft === null) {
      return;
    }
    const typed = typedDisplayValue(parameter, draft);
    setInvalid(typed === null);

    if (typed !== null) {
      setDraft(null);

      // An unchanged number keeps the value as it is, to the last bit, and any result.
      if (!isShownValue(parameter, displayed, typed)) {
        onChange(displayToCore(parameter, typed));
      }
    }
  };
  const setDisplayed = (next: number) => {
    setDraft(null);
    setInvalid(false);
    onChange(displayToCore(parameter, next));
  };
  const type = (next: string) => {
    setDraft(next);
    setInvalid(false);
  };

  return {
    draft,
    invalid,
    hintOpen,
    setHintOpen,
    commitDraft,
    setDisplayed,
    type,
  };
};

const ParameterHint = ({
  label,
  hintText,
  open,
  onOpenChange,
}: {
  label: string;
  hintText: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) => (
  // Hover and focus open it, and so does a tap, as a touch screen has no hover.
  <Tooltip open={open} onOpenChange={onOpenChange}>
    <TooltipTrigger asChild>
      <button
        type="button"
        aria-label={plainSubscripts(text.about(label))}
        onClick={(event) => {
          // The trigger would close it on a click.
          event.preventDefault();
          onOpenChange(true);
        }}
        className="-m-1 inline-flex size-6 items-center justify-center rounded-full text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50"
      >
        <InfoIcon className="size-3.5" aria-hidden="true" />
      </button>
    </TooltipTrigger>
    <TooltipContent className="max-w-64">
      <Subscripted text={hintText} />
    </TooltipContent>
  </Tooltip>
);

// Blue for electrons and red for holes, as band types are usually drawn.
const BandBadge = ({
  band,
}: {
  band: NonNullable<ReturnType<typeof bandType>>;
}) => (
  <Badge
    variant={band.conduction ? "info" : "outline"}
    className={cn(
      "px-1 py-0 text-[10px]",
      !band.conduction &&
        "border-destructive-border bg-destructive-background text-destructive-foreground",
    )}
    title={band.name}
  >
    <span aria-hidden="true">{band.short}</span>
    <span className="sr-only">{band.name}</span>
  </Badge>
);

const RoleBadges = ({
  parameter,
  value,
  held,
}: {
  parameter: Parameter;
  value: number;
  held: Held;
}) => {
  const band = bandType(parameter, value);

  return (
    <>
      {band !== null && <BandBadge band={band} />}
      {parameter.role === "fixed" && (
        <Badge variant="secondary">{text.fixed}</Badge>
      )}
      {held?.value === true && <Badge variant="secondary">{text.held}</Badge>}
    </>
  );
};

/**
 * A span triggers the tooltip: as the trigger, the Toggle would take the tooltip's data-state and
 * lose its pressed style, and while a fit disables it, it takes no hover.
 */
const HoldToggle = ({
  held,
  label,
  disabled,
}: {
  held: NonNullable<Held>;
  label: string;
  disabled: boolean;
}) => (
  <Tooltip>
    <TooltipTrigger asChild>
      <span className="ml-auto inline-flex">
        <Toggle
          variant="outline"
          size="sm"
          className="size-7 min-w-7"
          disabled={disabled}
          pressed={held.value}
          onPressedChange={held.onChange}
          aria-label={plainSubscripts(text.hold(label))}
        >
          {held.value ? (
            <LockIcon aria-hidden="true" />
          ) : (
            <LockOpenIcon aria-hidden="true" />
          )}
        </Toggle>
      </span>
    </TooltipTrigger>
    <TooltipContent className="max-w-64">
      {held.value ? text.heldByYou : text.eligibleToFit}
    </TooltipContent>
  </Tooltip>
);

/** Set by the mode: closed, and focusable so that its reason can be read, but not a toggle. */
const ModeLock = ({ label }: { label: string }) => (
  <Tooltip>
    <TooltipTrigger asChild>
      <button
        type="button"
        aria-disabled="true"
        aria-label={plainSubscripts(text.setByMode(label))}
        onClick={(event) => {
          event.preventDefault();
        }}
        className="ml-auto inline-flex size-7 min-w-7 cursor-not-allowed items-center justify-center rounded-md border bg-muted text-muted-foreground outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
      >
        <LockIcon className="size-4" aria-hidden="true" />
      </button>
    </TooltipTrigger>
    <TooltipContent className="max-w-64">{text.setByModeHint}</TooltipContent>
  </Tooltip>
);

const sliderKeyDown = ({
  parameter,
  displayed,
  setDisplayed,
}: {
  parameter: Parameter;
  displayed: number;
  setDisplayed: (next: number) => void;
}) => {
  return (event: KeyboardEvent) => {
    const steps = KEY_STEPS[event.key];

    if (steps !== undefined) {
      event.preventDefault();
      const multiplier = event.shiftKey && Math.abs(steps) === 1 ? 10 : 1;
      const next = steppedDisplayValue(
        parameter,
        displayed,
        steps * multiplier,
      );

      if (next !== displayed) {
        setDisplayed(next);
      }
    }
  };
};

const ParameterSlider = ({
  parameter,
  label,
  disabled,
  displayed,
  setDisplayed,
}: {
  parameter: Parameter;
  label: string;
  disabled: boolean;
  displayed: number;
  setDisplayed: (next: number) => void;
}) => {
  const { minimum, maximum } = parameter.display_range;

  return (
    <Slider
      aria-label={plainSubscripts(label)}
      disabled={disabled}
      min={minimum}
      max={maximum}
      step={sliderStep(parameter)}
      // A fit can end outside the control's range, and the number shows where.
      value={[Math.min(maximum, Math.max(minimum, displayed))]}
      onValueChange={([next]) => {
        if (next !== undefined && next !== displayed) {
          setDisplayed(next);
        }
      }}
      onKeyDown={sliderKeyDown({ parameter, displayed, setDisplayed })}
    />
  );
};

const OutOfRange = ({
  id,
  parameter,
  label,
}: {
  id: string;
  parameter: Parameter;
  label: string;
}) => {
  // A typed value may go past the slider where the description allows, as the fixed SPB mass.
  const entry = entryRange(parameter);

  return (
    <span id={id} role="alert" className="text-xs text-destructive">
      <Subscripted
        text={`${label}: ${text.outOfRange(
          formatNumber(shownValue(parameter, entry.minimum)),
          formatNumber(shownValue(parameter, entry.maximum)),
        )}`}
      />
    </span>
  );
};

const ValueInput = ({
  id,
  parameter,
  disabled,
  describedBy,
  invalid,
  displayed,
  draft,
  onType,
  onCommit,
}: {
  id: string;
  parameter: Parameter;
  disabled: boolean;
  describedBy: string;
  invalid: boolean;
  displayed: number;
  draft: string | null;
  onType: (draft: string) => void;
  onCommit: () => void;
}) => (
  <Input
    id={id}
    disabled={disabled}
    // As a text field, it shows the same format everywhere. Some keypads for decimals have no minus.
    inputMode={parameter.display_range.minimum < 0 ? "text" : "decimal"}
    autoComplete="off"
    aria-describedby={describedBy}
    className="h-7 w-24 flex-none text-right font-mono text-[13px]"
    aria-invalid={invalid}
    title={formatNumber(displayed)}
    value={draft ?? formatNumber(shownValue(parameter, displayed))}
    onChange={(event) => {
      onType(event.target.value);
    }}
    onBlur={onCommit}
    onKeyDown={(event) => {
      if (event.key === "Enter") {
        onCommit();
      }
    }}
  />
);

const RangeEnds = ({ parameter }: { parameter: Parameter }) => (
  <div className="flex justify-between font-mono text-[11px] text-muted-foreground">
    <span>
      {formatNumber(shownValue(parameter, parameter.display_range.minimum))}
    </span>
    <span>
      {formatNumber(shownValue(parameter, parameter.display_range.maximum))}
    </span>
  </div>
);

interface ParameterControlProps {
  parameter: Parameter;
  model: string | undefined;
  law: string | null;
  offered: readonly string[];
  /** While a fit moves the values, as it would overwrite a change. */
  disabled: boolean;
  /** In core units. */
  value: number;
  onChange: (value: number) => void;
  held?: Held;
}

export const ParameterControl = ({
  parameter,
  value,
  disabled,
  onChange,
  held,
  model,
  law,
  offered,
}: ParameterControlProps) => {
  const id = useId();
  const hintText = parameterHint(parameter, model, law, offered);
  const hintId = useId();
  const errorId = useId();
  const label = text.labels[parameter.name] ?? parameterSymbol(parameter.name);
  const displayed = tidy(coreToDisplay(parameter, value));
  const {
    draft,
    invalid,
    hintOpen,
    setHintOpen,
    commitDraft,
    setDisplayed,
    type,
  } = useParameterDraft({ parameter, displayed, onChange });

  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center justify-between gap-3">
        <div className="flex min-w-0 flex-wrap items-center gap-x-1 gap-y-1">
          <label htmlFor={id} className="text-[13px] font-medium">
            <Subscripted text={label} />
          </label>
          <ParameterHint
            label={label}
            hintText={hintText}
            open={hintOpen}
            onOpenChange={setHintOpen}
          />
          <RoleBadges parameter={parameter} value={value} held={held} />
        </div>
        {/* The value stays editable while held: it is the value the fit keeps. */}
        {held !== undefined && (
          <HoldToggle held={held} label={label} disabled={disabled} />
        )}
        {parameter.role === "fixed" && <ModeLock label={label} />}
        <ValueInput
          id={id}
          parameter={parameter}
          disabled={disabled}
          describedBy={invalid ? `${hintId} ${errorId}` : hintId}
          invalid={invalid}
          displayed={displayed}
          draft={draft}
          onType={type}
          onCommit={commitDraft}
        />
      </div>
      {/* The tooltip shows it on demand, and the field keeps it as its description. */}
      <span id={hintId} className="sr-only">
        {plainSubscripts(hintText)}
      </span>
      <ParameterSlider
        parameter={parameter}
        label={label}
        disabled={disabled}
        displayed={displayed}
        setDisplayed={setDisplayed}
      />
      <RangeEnds parameter={parameter} />
      {invalid && (
        <OutOfRange id={errorId} parameter={parameter} label={label} />
      )}
    </div>
  );
};
