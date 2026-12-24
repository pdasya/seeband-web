import { type Dispatch, type SetStateAction, useState } from "react";

import {
  BoundsRow,
  coreToDisplay,
  DegeneracyFields,
  FIT_MODEL_STRINGS,
  parameterSymbol,
  shownValue,
} from "@entities/fit-model";
import {
  type FitAssumptions,
  SESSION_STRINGS,
  useModelModes,
  useSessionStore,
} from "@entities/session";
import type { Schema } from "@shared/api";
import { formatNumber } from "@shared/lib/numbers";
import { plainSubscripts, Subscripted } from "@shared/lib/subscripts";
import { Button } from "@shared/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@shared/ui/dialog";

const { fit: fitText } = SESSION_STRINGS;
const { parameters: parameterText } = FIT_MODEL_STRINGS;
const text = fitText.review;

/** They can change them here, or accept them as shown; nothing else does either for them. */
export const FitReview = ({
  review,
  onAccept,
  onCancel,
}: {
  review: {
    mode: Schema<"FitModeResponse">;
    assumptions: FitAssumptions;
  } | null;
  onAccept: () => void;
  onCancel: () => void;
}) => {
  // Rows that hold no valid bounds, which the dialog will not accept, so as not to drop them unsaid.
  const [invalidRows, setInvalidRows] = useState<ReadonlySet<string>>(
    new Set(),
  );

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
          <ReviewBoundsTable
            modeId={review.mode.id}
            bounds={review.assumptions.bounds}
            onValidity={setInvalidRows}
          />
          {review.assumptions.degeneracy !== null && (
            <ReviewValleys
              modeId={review.mode.id}
              degeneracy={review.assumptions.degeneracy}
            />
          )}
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
};

/** Bounds the description does not let change, shown so that they too are seen and accepted. */
const FixedBoundsRow = ({
  parameter,
  lower,
  upper,
}: {
  parameter: FitAssumptions["bounds"][number]["parameter"];
  lower: number;
  upper: number;
}) => {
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
};

type ReviewBounds = FitAssumptions["bounds"][number];

const EditableBoundsRow = ({
  modeId,
  parameter,
  bounds,
  onValidity,
}: {
  modeId: string;
  parameter: ReviewBounds["parameter"];
  bounds: ReviewBounds["bounds"];
  onValidity: Dispatch<SetStateAction<ReadonlySet<string>>>;
}) => {
  const setBounds = useSessionStore((state) => state.setCustomBounds);
  // The editor shows a mode of the loaded models, so the list is there.
  const modes = useModelModes() ?? [];

  return (
    <BoundsRow
      parameter={parameter}
      bounds={bounds}
      disabled={false}
      onChange={(next) => {
        const defaults = parameter.fit_bounds;
        const same =
          defaults != null &&
          next.lower === defaults.lower &&
          next.upper === defaults.upper;
        setBounds(modeId, parameter.name, same ? null : next, modes);
      }}
      onValidity={(invalid) => {
        onValidity((rows) => {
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
  );
};

const ReviewValleys = ({
  modeId,
  degeneracy,
}: {
  modeId: string;
  degeneracy: NonNullable<FitAssumptions["degeneracy"]>;
}) => {
  const setSelection = useSessionStore((state) => state.setSelection);

  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-[13px] font-medium">{text.valleys}</span>
      <DegeneracyFields
        key={modeId}
        band1={degeneracy.band1}
        band2={degeneracy.band2}
        onBand1Commit={(band1Degeneracy) => {
          setSelection({ band1Degeneracy });
        }}
        onBand2Commit={(band2Degeneracy) => {
          setSelection({ band2Degeneracy });
        }}
      />
    </div>
  );
};

const ReviewBoundsTable = ({
  modeId,
  bounds,
  onValidity,
}: {
  modeId: string;
  bounds: FitAssumptions["bounds"];
  onValidity: Dispatch<SetStateAction<ReadonlySet<string>>>;
}) => (
  <div className="flex flex-col gap-2">
    <div className="grid grid-cols-[3.5rem_1fr_1fr] gap-2 text-xs text-muted-foreground">
      <span />
      <span className="text-right">{parameterText.boundLowerTitle}</span>
      <span className="text-right">{parameterText.boundUpperTitle}</span>
    </div>
    {bounds.map(({ parameter, bounds: rowBounds }) =>
      parameter.bounds_editable ? (
        <EditableBoundsRow
          key={`${modeId}:${parameter.name}`}
          modeId={modeId}
          parameter={parameter}
          bounds={rowBounds}
          onValidity={onValidity}
        />
      ) : (
        <FixedBoundsRow
          key={`${modeId}:${parameter.name}`}
          parameter={parameter}
          lower={rowBounds.lower}
          upper={rowBounds.upper}
        />
      ),
    )}
  </div>
);
