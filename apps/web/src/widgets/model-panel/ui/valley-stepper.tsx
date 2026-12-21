import { MinusIcon, PlusIcon } from "lucide-react";
import { type ReactNode, useState } from "react";

import {
  FIT_MODEL_STRINGS,
  MAX_VALLEYS,
  positiveOrNull,
} from "@entities/fit-model";
import { formatNumber } from "@shared/lib/numbers";

const { model: text } = FIT_MODEL_STRINGS;

const SUBSCRIPT_DIGITS = ["₁", "₂", "₃"];

const BUTTON =
  "inline-flex size-7 shrink-0 items-center justify-center border border-input bg-background text-foreground outline-none hover:bg-accent focus-visible:z-10 focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:opacity-50 [&_svg]:size-3.5";

/** A whole number of valleys from 1 to the limit, or null. */
const valleysOrNull = (draft: string): number | null => {
  const parsed = positiveOrNull(draft);

  return parsed !== null && Number.isInteger(parsed) && parsed <= MAX_VALLEYS
    ? parsed
    : null;
};

const useValleyDraft = ({
  value,
  onInvalidChange,
  onCommit,
}: {
  value: number;
  onInvalidChange: (invalid: boolean) => void;
  onCommit: (value: number) => void;
}) => {
  const [draft, setDraft] = useState(formatNumber(value));
  const [shown, setShown] = useState(value);

  if (shown !== value) {
    setShown(value);
    setDraft(formatNumber(value));
  }
  const step = (by: number) => {
    const next = Math.min(MAX_VALLEYS, Math.max(1, value + by));
    onInvalidChange(false);

    if (next !== value) {
      onCommit(next);
    }
  };
  const commit = () => {
    const number = valleysOrNull(draft);
    onInvalidChange(number === null);

    if (number !== null) {
      setDraft(formatNumber(number));

      if (number !== value) {
        onCommit(number);
      }
    }
  };

  return { draft, setDraft, step, commit };
};

const StepButton = ({
  side,
  label,
  disabled,
  onClick,
  children,
}: {
  side: "rounded-l-md" | "rounded-r-md";
  label: string;
  disabled: boolean;
  onClick: () => void;
  children: ReactNode;
}) => (
  <button
    type="button"
    className={`${BUTTON} ${side}`}
    aria-label={label}
    disabled={disabled}
    onClick={onClick}
  >
    {children}
  </button>
);

export const ValleyStepper = ({
  band,
  value,
  invalid,
  errorId,
  onInvalidChange,
  onCommit,
}: {
  band: number;
  value: number;
  invalid: boolean;
  errorId: string;
  onInvalidChange: (invalid: boolean) => void;
  onCommit: (value: number) => void;
}) => {
  const card = text.bandCard;
  const { draft, setDraft, step, commit } = useValleyDraft({
    value,
    onInvalidChange,
    onCommit,
  });

  return (
    <div className="flex shrink-0 items-center">
      <StepButton
        side="rounded-l-md"
        label={card.decrease(band)}
        disabled={value <= 1}
        onClick={() => {
          step(-1);
        }}
      >
        <MinusIcon aria-hidden="true" />
      </StepButton>
      <input
        className="h-7 w-8 border-y border-input bg-background text-center font-mono text-[13px] outline-none focus-visible:z-10 focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-invalid:border-destructive"
        inputMode="numeric"
        autoComplete="off"
        aria-label={`N${SUBSCRIPT_DIGITS[band - 1] ?? String(band)}`}
        aria-invalid={invalid}
        aria-describedby={invalid ? errorId : undefined}
        value={draft}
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
      <StepButton
        side="rounded-r-md"
        label={card.increase(band)}
        disabled={value >= MAX_VALLEYS}
        onClick={() => {
          step(1);
        }}
      >
        <PlusIcon aria-hidden="true" />
      </StepButton>
    </div>
  );
};
