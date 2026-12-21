import { useId, useState } from "react";

import type { Schema } from "@shared/api";
import { plainSubscripts, Subscripted } from "@shared/lib/subscripts";
import { Input } from "@shared/ui/input";

import { FIT_MODEL_STRINGS } from "../config/strings";
import { committedBounds, shownBound } from "../lib/bounds-draft";
import { parameterSymbol } from "../model/parameters";

const { parameters: text } = FIT_MODEL_STRINGS;

const useBoundsDrafts = ({
  parameter,
  bounds,
  onChange,
  onValidity,
}: {
  parameter: Schema<"ParameterResponse">;
  bounds: Schema<"BoundsInput">;
  onChange: (bounds: Schema<"BoundsInput">) => void;
  onValidity: (invalid: boolean) => void;
}) => {
  const [lowerDraft, setLowerDraft] = useState<string | null>(null);
  const [upperDraft, setUpperDraft] = useState<string | null>(null);
  const [invalid, setInvalid] = useState(false);

  const markInvalid = (next: boolean) => {
    setInvalid(next);
    onValidity(next);
  };

  // Both ends count together, so they are checked as focus leaves the row, not each field.
  const commit = () => {
    const committed = committedBounds(parameter, bounds, {
      lower: lowerDraft,
      upper: upperDraft,
    });

    if (committed === null) {
      markInvalid(true);

      return;
    }
    markInvalid(false);
    setLowerDraft(null);
    setUpperDraft(null);

    if (committed.changed) {
      onChange(committed.bounds);
    }
  };

  return {
    lowerDraft,
    upperDraft,
    invalid,
    setLowerDraft,
    setUpperDraft,
    markInvalid,
    commit,
  };
};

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
  const {
    lowerDraft,
    upperDraft,
    invalid,
    setLowerDraft,
    setUpperDraft,
    markInvalid,
    commit,
  } = useBoundsDrafts({ parameter, bounds, onChange, onValidity });
  const symbol = parameterSymbol(parameter.name);
  const shown = (core: number) => shownBound(parameter, core);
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
