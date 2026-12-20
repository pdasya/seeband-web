import { useId, useState } from "react";

import type { Schema } from "@shared/api";
import { formatNumber, parseNumber } from "@shared/lib/numbers";
import { plainSubscripts, Subscripted } from "@shared/lib/subscripts";
import { Input } from "@shared/ui/input";

import { FIT_MODEL_STRINGS } from "../config/strings";
import {
  coreToDisplay,
  displayToCore,
  parameterSymbol,
  shownValue,
} from "../model/parameters";

const { parameters: text } = FIT_MODEL_STRINGS;

export const BoundsRow = ({
  parameter,
  bounds,
  disabled,
  onChange,
  onValidity,
}: {
  parameter: Schema<"ParameterResponse">;
  /** In core units. */
  bounds: Schema<"BoundsInput">;
  disabled: boolean;
  onChange: (bounds: Schema<"BoundsInput">) => void;
  onValidity: (invalid: boolean) => void;
}) => {
  const errorId = useId();
  const [lowerDraft, setLowerDraft] = useState<string | null>(null);
  const [upperDraft, setUpperDraft] = useState<string | null>(null);
  const [invalid, setInvalid] = useState(false);
  const symbol = parameterSymbol(parameter.name);
  const shown = (core: number) =>
    formatNumber(shownValue(parameter, coreToDisplay(parameter, core)));

  const markInvalid = (next: boolean) => {
    setInvalid(next);
    onValidity(next);
  };

  // Both ends count together, so they are checked as focus leaves the row, not each field.
  const commit = () => {
    const lowerText = lowerDraft ?? shown(bounds.lower);
    const upperText = upperDraft ?? shown(bounds.upper);
    const lowerTyped = parseNumber(lowerText);
    const upperTyped = parseNumber(upperText);

    if (lowerTyped === null || upperTyped === null) {
      markInvalid(true);

      return;
    }
    // An unchanged text keeps the exact value, which it shows shortened.
    const lowerSame = lowerText === shown(bounds.lower);
    const upperSame = upperText === shown(bounds.upper);
    // A default bound typed as it shows is that bound, as an energy in eV shows rounded.
    const typedBound = (
      text: string,
      typed: number,
      end: "lower" | "upper",
    ) => {
      const fallback = parameter.fit_bounds?.[end];

      return fallback !== undefined && text === shown(fallback)
        ? fallback
        : displayToCore(parameter, typed);
    };
    const next = {
      lower: lowerSame
        ? bounds.lower
        : typedBound(lowerText, lowerTyped, "lower"),
      upper: upperSame
        ? bounds.upper
        : typedBound(upperText, upperTyped, "upper"),
    };

    if (next.lower >= next.upper) {
      markInvalid(true);

      return;
    }
    markInvalid(false);
    setLowerDraft(null);
    setUpperDraft(null);

    if (!lowerSame || !upperSame) {
      onChange(next);
    }
  };
  const fieldProps = {
    disabled,
    inputMode: "text" as const,
    autoComplete: "off",
    "aria-invalid": invalid,
    "aria-describedby": invalid ? errorId : undefined,
    className: "h-8 text-right font-mono text-[13px]",
    onKeyDown: (event: { key: string }) => {
      if (event.key === "Enter") {
        commit();
      }
    },
  };

  return (
    <div className="flex flex-col gap-1">
      <div
        className="grid grid-cols-[3.5rem_1fr_1fr] items-center gap-2"
        onBlur={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget)) {
            commit();
          }
        }}
      >
        <span className="text-[13px] font-medium">
          <Subscripted text={symbol} />
        </span>
        <Input
          {...fieldProps}
          aria-label={plainSubscripts(text.boundLower(symbol))}
          value={lowerDraft ?? shown(bounds.lower)}
          onChange={(event) => {
            setLowerDraft(event.target.value);
            markInvalid(false);
          }}
        />
        <Input
          {...fieldProps}
          aria-label={plainSubscripts(text.boundUpper(symbol))}
          value={upperDraft ?? shown(bounds.upper)}
          onChange={(event) => {
            setUpperDraft(event.target.value);
            markInvalid(false);
          }}
        />
      </div>
      {invalid && (
        <span id={errorId} role="alert" className="text-xs text-destructive">
          {text.boundsInvalid}
        </span>
      )}
    </div>
  );
};
