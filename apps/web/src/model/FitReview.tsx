import { useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { formatNumber } from "@/lib/numbers";
import { plainSubscripts, Subscripted } from "@/lib/subscripts";
import { BoundsRow } from "@/model/BoundsEditor";
import type { FitAssumptions } from "@/model/fitAssumptions";
import { DegeneracyFields } from "@/model/ModelPanel";
import { coreToDisplay, parameterSymbol, shownValue } from "@/model/parameters";
import type { FitModeDescription } from "@/model/selection";
import { useSessionStore } from "@/session/store";
import { STRINGS } from "@/strings";

const { fit: fitText, parameters: parameterText } = STRINGS;
const text = fitText.review;

/**
 * What Run fit shows before a fit whose bounds and valley multiplicities the user has not accepted
 * as they stand (#260). They can change them here, or accept them as shown; nothing else does
 * either for them.
 */
export function FitReview({
  review,
  onAccept,
  onCancel,
}: {
  review: { mode: FitModeDescription; assumptions: FitAssumptions } | null;
  onAccept: () => void;
  onCancel: () => void;
}) {
  // Rows that hold no valid bounds, which the dialog will not accept, so as not to drop them unsaid.
  const [invalidRows, setInvalidRows] = useState<ReadonlySet<string>>(
    new Set(),
  );
  const setBounds = useSessionStore((state) => state.setCustomBounds);
  const setSelection = useSessionStore((state) => state.setSelection);

  return (
    <Dialog
      open={review !== null}
      onOpenChange={(open) => {
        if (!open) {
          setInvalidRows(new Set());
          onCancel();
        }
      }}
    >
      {review !== null && (
        <DialogContent
          closeLabel={text.close}
          // A click beside it is too easily made to close it on what was being typed.
          onInteractOutside={(event) => {
            event.preventDefault();
          }}
        >
          <DialogHeader>
            <DialogTitle>{text.title}</DialogTitle>
            <DialogDescription>
              {review.assumptions.degeneracy === null
                ? text.hintNoValleys
                : text.hint}
            </DialogDescription>
          </DialogHeader>
          <div className="flex flex-col gap-2">
            <div className="grid grid-cols-[3.5rem_1fr_1fr] gap-2 text-xs text-muted-foreground">
              <span />
              <span className="text-right">
                {parameterText.boundLowerTitle}
              </span>
              <span className="text-right">
                {parameterText.boundUpperTitle}
              </span>
            </div>
            {review.assumptions.bounds.map(({ parameter, bounds }) =>
              parameter.bounds_editable ? (
                <BoundsRow
                  key={`${review.mode.id}:${parameter.name}`}
                  parameter={parameter}
                  bounds={bounds}
                  disabled={false}
                  onChange={(next) => {
                    const defaults = parameter.fit_bounds;
                    const same =
                      defaults != null &&
                      next.lower === defaults.lower &&
                      next.upper === defaults.upper;
                    setBounds(
                      review.mode.id,
                      parameter.name,
                      same ? null : next,
                    );
                  }}
                  onValidity={(invalid) => {
                    setInvalidRows((rows) => {
                      const next = new Set(rows);
                      if (invalid) {
                        next.add(parameter.name);
                      } else {
                        next.delete(parameter.name);
                      }
                      return next;
                    });
                  }}
                />
              ) : (
                <FixedBoundsRow
                  key={`${review.mode.id}:${parameter.name}`}
                  parameter={parameter}
                  lower={bounds.lower}
                  upper={bounds.upper}
                />
              ),
            )}
          </div>
          {review.assumptions.degeneracy !== null && (
            <div className="flex flex-col gap-1.5">
              <span className="text-[13px] font-medium">{text.valleys}</span>
              <DegeneracyFields
                key={review.mode.id}
                band1={review.assumptions.degeneracy.band1}
                band2={review.assumptions.degeneracy.band2}
                onBand1Commit={(band1Degeneracy) => {
                  setSelection({ band1Degeneracy });
                }}
                onBand2Commit={(band2Degeneracy) => {
                  setSelection({ band2Degeneracy });
                }}
              />
            </div>
          )}
          <p className="m-0 text-xs text-muted-foreground">
            {text.notEvidence}
          </p>
          <DialogFooter>
            <Button
              variant="ghost"
              onClick={() => {
                setInvalidRows(new Set());
                onCancel();
              }}
            >
              {text.cancel}
            </Button>
            <Button
              disabled={invalidRows.size > 0}
              onClick={() => {
                onAccept();
              }}
            >
              {text.accept}
            </Button>
          </DialogFooter>
        </DialogContent>
      )}
    </Dialog>
  );
}

/** Bounds the description does not let change, shown so that they too are seen and accepted. */
function FixedBoundsRow({
  parameter,
  lower,
  upper,
}: {
  parameter: FitAssumptions["bounds"][number]["parameter"];
  lower: number;
  upper: number;
}) {
  const symbol = parameterSymbol(parameter.name);
  const shown = (core: number) =>
    formatNumber(shownValue(parameter, coreToDisplay(parameter, core)));
  return (
    <div
      className="grid grid-cols-[3.5rem_1fr_1fr] items-center gap-2 text-[13px]"
      aria-label={plainSubscripts(`${symbol}, ${text.fixed}`)}
    >
      <span className="font-medium">
        <Subscripted text={symbol} />
      </span>
      <span className="text-right font-mono">{shown(lower)}</span>
      <span className="text-right font-mono">
        {shown(upper)}{" "}
        <span className="font-sans text-xs text-muted-foreground">
          ({text.fixed})
        </span>
      </span>
    </div>
  );
}
