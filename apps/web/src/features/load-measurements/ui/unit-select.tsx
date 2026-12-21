import type { Ref } from "react";

import {
  MEASUREMENT_STRINGS,
  type Role,
  type Unit,
  UNITS_OF,
} from "@entities/measurement";
import { SHARED_STRINGS } from "@shared/config";
import { plainSubscripts } from "@shared/lib/subscripts";
import { cn } from "@shared/lib/utils";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from "@shared/ui/select";

const { data: text } = MEASUREMENT_STRINGS;

/** The name replaces the shown unit for a screen reader, so it names the unit too. */
const unitName = ({
  label,
  ariaLabel,
  assumed,
  value,
}: {
  label: string;
  ariaLabel: string | undefined;
  assumed: boolean;
  value: Unit;
}): string => {
  const unit = SHARED_STRINGS.data.units[value];

  if (ariaLabel === undefined) {
    return assumed ? text.unitAssumedOf(label, unit) : text.unitOf(label);
  }

  return assumed ? text.unitAssumedNamed(ariaLabel, unit) : ariaLabel;
};

const UnitItems = ({ role }: { role: Role }) =>
  role === "resistivity"
    ? // Grouped by length unit, so a prefix is not mistaken across m and cm.
      (["metre", "centimetre"] as const).map((group) => (
        <SelectGroup key={group}>
          <SelectLabel>{text.unitGroups[group]}</SelectLabel>
          {UNITS_OF[role]
            .filter((unit) => unit.endsWith("cm") === (group === "centimetre"))
            .map((unit) => (
              <SelectItem key={unit} value={unit} className="font-mono">
                {SHARED_STRINGS.data.units[unit]}
              </SelectItem>
            ))}
        </SelectGroup>
      ))
    : UNITS_OF[role].map((unit) => (
        <SelectItem key={unit} value={unit} className="font-mono">
          {SHARED_STRINGS.data.units[unit]}
        </SelectItem>
      ));

/** An `assumed` unit shows none selected, so even choosing the same unit is the user's choice. */
export const UnitSelect = ({
  role,
  value,
  label,
  assumed = false,
  disabled = false,
  onChange,
  ref,
  ariaLabel,
  prefix,
}: {
  role: Role;
  value: Unit;
  label: string;
  assumed?: boolean;
  disabled?: boolean;
  onChange: (unit: Unit) => void;
  ref?: Ref<HTMLButtonElement>;
  ariaLabel?: string;
  prefix?: string;
}) => (
  <Select
    disabled={disabled}
    value={assumed ? "" : value}
    onValueChange={(chosen) => {
      onChange(chosen as Unit);
    }}
  >
    <SelectTrigger
      ref={ref}
      size="sm"
      data-prefix={prefix === undefined ? undefined : `${prefix} `}
      // Dashed and muted, as the unit is the placeholder: the card's note says why.
      className={cn(
        "w-full font-mono",
        // The prefix is drawn, not text, so the control's text stays its unit.
        prefix !== undefined &&
          "h-7 min-w-0 justify-start px-2 text-xs before:text-muted-foreground before:content-[attr(data-prefix)] [&>svg]:ml-auto",
        assumed && "border-dashed",
      )}
      // The name replaces the shown unit for a screen reader, so it names the unit too.
      aria-label={plainSubscripts(
        unitName({ label, ariaLabel, assumed, value }),
      )}
    >
      <SelectValue placeholder={SHARED_STRINGS.data.units[value]} />
    </SelectTrigger>
    <SelectContent>
      <UnitItems role={role} />
    </SelectContent>
  </Select>
);
