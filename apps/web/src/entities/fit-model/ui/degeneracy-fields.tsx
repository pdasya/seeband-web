import { useId, useState } from "react";

import { formatNumber } from "@shared/lib/numbers";
import { Input } from "@shared/ui/input";

import { FIT_MODEL_STRINGS } from "../config/strings";
import { positiveOrNull } from "../lib/positive-or-null";

const { model: text } = FIT_MODEL_STRINGS;

/** Commits on blur or Enter, and not when unchanged, as that would clear a result. */
const DegeneracyField = ({
  label,
  value,
  invalid,
  errorId,
  onInvalidChange,
  onCommit,
  compact = false,
}: {
  label: string;
  value: number;
  invalid: boolean;
  errorId: string;
  onInvalidChange: (invalid: boolean) => void;
  onCommit: (value: number) => void;
  compact?: boolean;
}) => {
  const id = useId();
  const [draft, setDraft] = useState(formatNumber(value));
  const commit = () => {
    const parsed = positiveOrNull(draft);
    const number = parsed !== null && Number.isInteger(parsed) ? parsed : null;
    onInvalidChange(number === null);

    if (number !== null) {
      setDraft(formatNumber(number));

      if (number !== value) {
        onCommit(number);
      }
    }
  };

  return (
    <div
      className={compact ? "flex items-center gap-1" : "flex flex-col gap-1.5"}
    >
      <label
        htmlFor={id}
        className={
          compact ? "w-5 text-[13px] font-medium" : "text-[13px] font-medium"
        }
      >
        {label}
      </label>
      <Input
        id={id}
        className={compact ? "h-8 w-9 px-1 text-center" : undefined}
        inputMode="decimal"
        autoComplete="off"
        value={draft}
        aria-invalid={invalid}
        aria-describedby={invalid ? errorId : undefined}
        onChange={(event) => {
          setDraft(event.target.value);
          onInvalidChange(false);
        }}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === "Enter") {
            commit();
          }
        }}
      />
    </div>
  );
};

export const DegeneracyFields = ({
  band1,
  band2,
  onBand1Commit,
  onBand2Commit,
}: {
  band1: number;
  band2: number;
  onBand1Commit: (value: number) => void;
  onBand2Commit: (value: number) => void;
}) => {
  const errorId = useId();
  const [band1Invalid, setBand1Invalid] = useState(false);
  const [band2Invalid, setBand2Invalid] = useState(false);

  return (
    <div className="flex flex-col gap-1.5">
      <div className="grid grid-cols-2 gap-3">
        <DegeneracyField
          label="N₁"
          value={band1}
          invalid={band1Invalid}
          errorId={errorId}
          onInvalidChange={setBand1Invalid}
          onCommit={onBand1Commit}
        />
        <DegeneracyField
          label="N₂"
          value={band2}
          invalid={band2Invalid}
          errorId={errorId}
          onInvalidChange={setBand2Invalid}
          onCommit={onBand2Commit}
        />
      </div>
      {band1Invalid || band2Invalid ? (
        <span id={errorId} role="alert" className="text-xs text-destructive">
          {text.degeneracyInvalid}
        </span>
      ) : (
        <span className="text-xs text-muted-foreground">
          {text.degeneracyHint}
        </span>
      )}
    </div>
  );
};
