import { PlusIcon, Trash2Icon } from "lucide-react";
import { useId, useState } from "react";

import {
  bandColor,
  type BandShape,
  type BandType,
  colorVar,
  FIT_MODEL_STRINGS,
  type Selection,
} from "@entities/fit-model";
import { useSessionStore } from "@entities/session";
import type { Schema } from "@shared/api";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@shared/ui/alert-dialog";
import { Button } from "@shared/ui/button";

import {
  addReason,
  bandLayout,
  shapeOptions,
  typeOptions,
} from "../lib/band-layout";
import {
  addOneBand,
  applyEdit,
  type BandContext,
  type PendingEdit,
  removeBandAt,
  setBandShape,
  setBandType,
  setBandValleys,
  type SwitchTo,
} from "../model/band-actions";
import { ChoiceGroup } from "./choice-group";
import { Explained } from "./explained";
import { ValleyStepper } from "./valley-stepper";

const { model: text, composition: compositionText } = FIT_MODEL_STRINGS;
const card = text.bandCard;

const NO_FLAGS: readonly boolean[] = [false, false, false];

/** A flag belongs to the band it was typed for, so other bands start without one. */
const useInvalidFlags = (selection: Selection) => {
  const [invalid, setInvalid] = useState<readonly boolean[]>(NO_FLAGS);
  const bandsKey = `${selection.model ?? ""}:${String(selection.bands?.length ?? 0)}`;
  const [flagsFor, setFlagsFor] = useState(bandsKey);

  if (flagsFor !== bandsKey) {
    setFlagsFor(bandsKey);
    setInvalid(NO_FLAGS);
  }
  const flag = (index: number, next: boolean) => {
    setInvalid((current) =>
      current.map((value, at) => (at === index ? next : value)),
    );
  };

  return { invalid, flag };
};

interface CardProps {
  index: number;
  context: BandContext;
  invalid: boolean;
  errorId: string;
  onInvalidChange: (invalid: boolean) => void;
  onPending: (pending: PendingEdit) => void;
}

const BandCardHead = ({
  index,
  context,
  invalid,
  errorId,
  onInvalidChange,
  onPending,
}: CardProps) => {
  const { count, valleys } = context.layout;
  const number = index + 1;
  const shown = count === 1 ? null : (valleys[index] ?? 1);
  const removeReason = count <= 1 ? card.lastBand : null;

  return (
    <div className="flex items-center gap-1.5">
      <span
        aria-hidden="true"
        className="size-2.5 shrink-0 rounded-full"
        style={{ backgroundColor: colorVar(bandColor(index)) }}
      />
      <span className="flex-1 text-[13px] font-semibold whitespace-nowrap">
        {compositionText.band(number)}
      </span>
      {shown !== null && (
        <>
          <span
            aria-hidden="true"
            className="text-[13px] text-muted-foreground"
          >
            N
          </span>
          <ValleyStepper
            band={number}
            value={shown}
            invalid={invalid}
            errorId={errorId}
            onInvalidChange={onInvalidChange}
            onCommit={(value) => {
              setBandValleys(context, index, value);
            }}
          />
        </>
      )}
      <Explained reason={removeReason}>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="size-7 text-muted-foreground aria-disabled:opacity-50"
          aria-label={card.remove(number)}
          aria-disabled={removeReason !== null}
          onClick={() => {
            if (removeReason !== null) {
              return;
            }
            const pending = removeBandAt(context, index);

            if (pending !== null) {
              onPending(pending);
            }
          }}
        >
          <Trash2Icon aria-hidden="true" />
        </Button>
      </Explained>
    </div>
  );
};

const BandCard = (props: CardProps) => {
  const { index, context } = props;
  const { layout } = context;
  const number = index + 1;

  return (
    <section
      aria-label={compositionText.band(number)}
      className="flex flex-col gap-2 rounded-md border p-2"
    >
      <BandCardHead {...props} />
      <div className="grid grid-cols-2 gap-1.5">
        <ChoiceGroup
          label={text.bandType(number)}
          hideLabel
          segmented
          value={layout.types[index] ?? null}
          onChange={(next) => {
            setBandType(context, index, next as BandType);
          }}
          options={typeOptions(layout, index)}
        />
        <ChoiceGroup
          label={text.bandShape(number)}
          hideLabel
          segmented
          value={layout.shapes[index] ?? "parabolic"}
          onChange={(next) => {
            setBandShape(context, index, next as BandShape);
          }}
          options={shapeOptions(layout)}
        />
      </div>
    </section>
  );
};

const NewReferenceDialog = ({
  pending,
  onClose,
  onConfirm,
}: {
  pending: PendingEdit | null;
  onClose: () => void;
  onConfirm: (pending: PendingEdit) => void;
}) => (
  <AlertDialog
    open={pending !== null}
    onOpenChange={(open) => {
      if (!open) {
        onClose();
      }
    }}
  >
    <AlertDialogContent>
      <AlertDialogHeader>
        <AlertDialogTitle>
          {card.newReference.title(pending?.band ?? 1)}
        </AlertDialogTitle>
        <AlertDialogDescription>
          {card.newReference.description(pending?.edit.newReference ?? 2)}
        </AlertDialogDescription>
      </AlertDialogHeader>
      <AlertDialogFooter>
        <AlertDialogCancel>{card.newReference.cancel}</AlertDialogCancel>
        <AlertDialogAction
          onClick={() => {
            if (pending !== null) {
              onConfirm(pending);
            }
            onClose();
          }}
        >
          {card.newReference.confirm}
        </AlertDialogAction>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>
);

const AddBandButton = ({ context }: { context: BandContext }) => {
  const reason = addReason(context.layout, card);

  return (
    <Explained reason={reason}>
      <Button
        type="button"
        variant="outline"
        className="h-8 w-full border-dashed bg-muted/50 text-[13px] font-medium aria-disabled:opacity-50"
        aria-disabled={reason !== null}
        onClick={() => {
          if (reason === null) {
            addOneBand(context);
          }
        }}
      >
        <PlusIcon aria-hidden="true" />
        {text.addBand}
      </Button>
    </Explained>
  );
};

export const BandCards = ({
  models,
  switchTo,
}: {
  models: readonly Schema<"ModelResponse">[];
  switchTo: SwitchTo;
}) => {
  const selection = useSessionStore((state) => state.selection);
  const parameters = useSessionStore((state) => state.parameters);
  const setSelection = useSessionStore((state) => state.setSelection);
  const errorId = useId();
  const { invalid, flag } = useInvalidFlags(selection);
  const [pending, setPending] = useState<PendingEdit | null>(null);
  const layout = bandLayout({ models, selection, parameters });
  const context: BandContext = {
    models,
    layout,
    scattering: selection.scattering,
    switchTo,
    setSelection,
  };

  return (
    <div className="flex flex-col gap-2">
      {layout.types.map((_, index) => (
        <BandCard
          key={index}
          index={index}
          context={context}
          invalid={invalid[index] === true}
          errorId={errorId}
          onInvalidChange={(next) => {
            flag(index, next);
          }}
          onPending={setPending}
        />
      ))}
      {invalid.some(Boolean) && (
        <span id={errorId} role="alert" className="text-xs text-destructive">
          {layout.count === 2 && !layout.kane
            ? text.degeneracyInvalid
            : compositionText.valleysInvalid}
        </span>
      )}
      <AddBandButton context={context} />
      <NewReferenceDialog
        pending={pending}
        onClose={() => {
          setPending(null);
        }}
        onConfirm={({ edit }) => {
          applyEdit(switchTo, edit);
        }}
      />
    </div>
  );
};
