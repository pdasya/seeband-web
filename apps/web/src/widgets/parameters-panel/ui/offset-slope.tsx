import { useId, useState } from "react";

import {
  FIT_MODEL_STRINGS,
  offsetSlope,
  shownSlope,
  SLOPE_LIMIT,
  typedSlope,
} from "@entities/fit-model";
import { isFitActive, useSessionStore } from "@entities/session";
import { Badge } from "@shared/ui/badge";
import { Input } from "@shared/ui/input";

import { ParameterHint } from "./parameter-hint";

const { explicitDpb: text, parameters: parameterText } = FIT_MODEL_STRINGS;

const SlopeHint = () => {
  const [open, setOpen] = useState(false);

  return (
    <ParameterHint
      label={text.slopeSymbol}
      hintText={text.slopeHint}
      open={open}
      onOpenChange={setOpen}
    />
  );
};

/** dΔ/dT among the bounds, as rarely set as they are. */
export const OffsetSlopeField = ({
  onValidity,
}: {
  onValidity: (invalid: boolean) => void;
}) => {
  const id = useId();
  const errorId = useId();
  const slope = useSessionStore((state) => offsetSlope(state.selection));
  const setSelection = useSessionStore((state) => state.setSelection);
  const active = useSessionStore((state) => isFitActive(state.fit));
  const [draft, setDraft] = useState<string | null>(null);
  const [invalid, setInvalid] = useState(false);

  const markInvalid = (next: boolean) => {
    setInvalid(next);
    onValidity(next);
  };
  const commit = () => {
    // An unchanged text keeps the exact value, and any result.
    if (draft === null || draft === shownSlope(slope)) {
      setDraft(null);
      markInvalid(false);

      return;
    }
    const typed = typedSlope(draft);
    markInvalid(typed === null);

    if (typed !== null) {
      setDraft(null);

      if (typed !== slope) {
        setSelection({ bandOffsetSlopeEvPerK: typed });
      }
    }
  };

  return (
    <div className="flex flex-col gap-1 border-t pt-3">
      <div className="flex items-center justify-between gap-3">
        <span className="inline-flex items-center gap-1">
          <label htmlFor={id} className="text-[13px] font-medium">
            {text.slopeLabel}
          </label>
          <SlopeHint />
        </span>
        <Input
          id={id}
          disabled={active}
          inputMode="text"
          autoComplete="off"
          aria-invalid={invalid}
          aria-describedby={invalid ? errorId : undefined}
          className="h-8 w-24 flex-none text-right font-mono text-[13px]"
          value={draft ?? shownSlope(slope)}
          onChange={(event) => {
            setDraft(event.target.value);
            markInvalid(false);
          }}
          onBlur={commit}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              commit();
            }
          }}
        />
      </div>
      {invalid && (
        <span id={errorId} role="alert" className="text-xs text-destructive">
          {text.slopeInvalid(SLOPE_LIMIT)}
        </span>
      )}
    </div>
  );
};

/** The slope the curves are drawn with, so that one set in the dialog is never out of sight. */
export const OffsetSlopeRow = () => {
  const slope = useSessionStore((state) => offsetSlope(state.selection));

  if (slope === 0) {
    return null;
  }

  return (
    <div className="flex items-center justify-between gap-3">
      <span className="inline-flex items-center gap-1 text-[13px] font-medium">
        {text.slopeSymbol}
        <SlopeHint />
        <Badge variant="secondary">{parameterText.fixed}</Badge>
      </span>
      <span className="font-mono text-[13px]">
        {`${shownSlope(slope)} ${text.slopeUnit}`}
      </span>
    </div>
  );
};
