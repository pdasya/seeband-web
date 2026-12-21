import { type ReactNode, useId } from "react";

import { plainSubscripts, Subscripted } from "@shared/lib/subscripts";
import { ToggleGroup, ToggleGroupItem } from "@shared/ui/toggle-group";
import { Tooltip, TooltipContent, TooltipTrigger } from "@shared/ui/tooltip";

export const Group = ({
  label,
  hideLabel = false,
  children,
}: {
  label: string;
  hideLabel?: boolean;
  children: ReactNode;
}) => (
  <div className="flex flex-col gap-1.5">
    {!hideLabel && (
      <span className="text-[13px] font-medium">
        <Subscripted text={label} />
      </span>
    )}
    {children}
  </div>
);

interface ChoiceOption {
  id: string;
  label: string;
  disabled?: boolean;
  hint?: string;
  ariaLabel?: string;
}

// A tooltip's trigger sets its own data-state, so being chosen shows from aria-checked.
const itemClass = ({
  segmented,
  compact,
}: {
  segmented: boolean;
  compact: boolean;
}): string =>
  segmented
    ? // zinc-600 on the muted track keeps 4.5:1; the chosen segment is white.
      "h-7 min-w-0 flex-1 px-1.5 text-[13px] font-medium text-zinc-600 hover:bg-transparent hover:text-foreground aria-checked:bg-background aria-checked:text-foreground aria-checked:shadow-sm data-[state=on]:bg-background data-[state=on]:text-foreground data-[state=on]:shadow-sm data-[spacing=0]:rounded-sm data-[spacing=0]:first:rounded-sm data-[spacing=0]:last:rounded-sm"
    : `flex-auto aria-checked:bg-accent aria-checked:text-accent-foreground${compact ? " h-8 px-1.5 text-[13px]" : ""}`;

const choiceItem = ({
  option,
  hintId,
  className,
}: {
  option: ChoiceOption;
  hintId: string;
  className: string;
}) => {
  const item = (
    <ToggleGroupItem
      key={option.id}
      value={option.id}
      {...(option.ariaLabel === undefined
        ? {}
        : { "aria-label": option.ariaLabel })}
      disabled={option.disabled === true}
      aria-describedby={
        option.hint === undefined ? undefined : `${hintId}-${option.id}`
      }
      className={className}
    >
      <Subscripted text={option.label} />
    </ToggleGroupItem>
  );

  return option.hint === undefined ? (
    item
  ) : (
    <Tooltip key={option.id}>
      <TooltipTrigger asChild>{item}</TooltipTrigger>
      <TooltipContent>
        <Subscripted text={option.hint} />
      </TooltipContent>
    </Tooltip>
  );
};

export const ChoiceGroup = ({
  label,
  hideLabel = false,
  compact = false,
  segmented = false,
  value,
  onChange,
  options,
}: {
  label: string;
  hideLabel?: boolean;
  compact?: boolean;
  segmented?: boolean;
  value: string | null;
  onChange: (value: string) => void;
  options: readonly ChoiceOption[];
}) => {
  const hintId = useId();
  const className = itemClass({ segmented, compact });

  return (
    <Group label={label} hideLabel={hideLabel}>
      <ToggleGroup
        type="single"
        variant={segmented ? "default" : "outline"}
        className={
          segmented ? "w-full gap-0.5 rounded-md bg-muted p-0.5" : "w-full"
        }
        aria-label={plainSubscripts(label)}
        value={value ?? ""}
        onValueChange={(next) => {
          // Pressing the chosen one would otherwise leave nothing chosen.
          if (next !== "") {
            onChange(next);
          }
        }}
      >
        {options.map((option) => choiceItem({ option, hintId, className }))}
      </ToggleGroup>
      {options.map(
        (option) =>
          option.hint !== undefined && (
            <span key={option.id} id={`${hintId}-${option.id}`} hidden>
              {option.hint}
            </span>
          ),
      )}
    </Group>
  );
};
