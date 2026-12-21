import { type KeyboardEvent, useId, useState } from "react";

import { FIT_MODEL_STRINGS, positiveOrNull } from "@entities/fit-model";
import { formatNumber } from "@shared/lib/numbers";
import { Input } from "@shared/ui/input";

import { Group } from "./choice-group";

const { model: text } = FIT_MODEL_STRINGS;

export const FitRangeFields = ({
  minK,
  maxK,
  onCommit,
}: {
  minK: number;
  maxK: number;
  onCommit: (minK: number, maxK: number) => void;
}) => {
  const errorId = useId();
  const [minDraft, setMinDraft] = useState(formatNumber(minK));
  const [maxDraft, setMaxDraft] = useState(formatNumber(maxK));
  const [invalid, setInvalid] = useState(false);
  // Both together, as the two bounds only mean something as a pair.
  const commit = () => {
    const low = positiveOrNull(minDraft);
    const high = positiveOrNull(maxDraft);
    const valid = low !== null && high !== null && low < high;
    setInvalid(!valid);

    if (valid && (low !== minK || high !== maxK)) {
      onCommit(low, high);
    }
  };
  const commitOnEnter = (event: KeyboardEvent) => {
    if (event.key === "Enter") {
      commit();
    }
  };

  return (
    <Group label={text.range}>
      <div className="grid grid-cols-2 gap-3">
        <Input
          className="h-8 px-2 text-[13px]"
          inputMode="decimal"
          autoComplete="off"
          aria-describedby={invalid ? errorId : undefined}
          aria-label={text.rangeMin}
          aria-invalid={invalid}
          value={minDraft}
          onChange={(event) => {
            setMinDraft(event.target.value);
            setInvalid(false);
          }}
          onBlur={commit}
          onKeyDown={commitOnEnter}
        />
        <Input
          className="h-8 px-2 text-[13px]"
          inputMode="decimal"
          autoComplete="off"
          aria-describedby={invalid ? errorId : undefined}
          aria-label={text.rangeMax}
          aria-invalid={invalid}
          value={maxDraft}
          onChange={(event) => {
            setMaxDraft(event.target.value);
            setInvalid(false);
          }}
          onBlur={commit}
          onKeyDown={commitOnEnter}
        />
      </div>
      {invalid && (
        <span id={errorId} role="alert" className="text-xs text-destructive">
          {text.rangeInvalid}
        </span>
      )}
    </Group>
  );
};
