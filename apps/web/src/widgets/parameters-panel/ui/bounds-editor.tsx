import { SettingsIcon } from "lucide-react";
import { type RefObject, useRef, useState } from "react";

import {
  BoundsRow,
  editableParameters,
  FIT_MODEL_STRINGS,
  parameterValues,
  takesOffsetSlope,
} from "@entities/fit-model";
import { isFitActive, useModelModes, useSessionStore } from "@entities/session";
import type { Schema } from "@shared/api";
import { Subscripted } from "@shared/lib/subscripts";
import { Button } from "@shared/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@shared/ui/dialog";
import { Tooltip, TooltipContent, TooltipTrigger } from "@shared/ui/tooltip";

import {
  type BoundsPreset,
  boundsPresets,
  isExploring,
  storedBounds,
} from "../lib/bounds-presets";
import { OffsetSlopeField } from "./offset-slope";

const { parameters: text } = FIT_MODEL_STRINGS;

type Mode = Schema<"FitModeResponse">;
/** Its name among the invalid rows. */
const SLOPE_ROW = "band_offset_slope";
type SetInvalidRows = (
  update: (rows: ReadonlySet<string>) => ReadonlySet<string>,
) => void;

const withRow =
  (name: string, invalid: boolean) =>
  (rows: ReadonlySet<string>): ReadonlySet<string> => {
    const next = new Set(rows);

    if (invalid) {
      next.add(name);
    } else {
      next.delete(name);
    }

    return next;
  };

const GearButton = ({
  gear,
  refocusing,
}: {
  gear: RefObject<HTMLButtonElement | null>;
  refocusing: RefObject<boolean>;
}) => {
  const [tipOpen, setTipOpen] = useState(false);

  return (
    <Tooltip
      open={tipOpen}
      onOpenChange={(next) => {
        if (!(next && refocusing.current)) {
          setTipOpen(next);
        }
      }}
    >
      <TooltipTrigger asChild>
        <DialogTrigger asChild>
          <Button
            ref={gear}
            variant="outline"
            size="icon-sm"
            aria-label={text.editBounds}
          >
            <SettingsIcon aria-hidden="true" />
          </Button>
        </DialogTrigger>
      </TooltipTrigger>
      <TooltipContent>{text.editBounds}</TooltipContent>
    </Tooltip>
  );
};

const BoundsRows = ({
  mode,
  editable,
  generation,
  setInvalidRows,
}: {
  mode: Mode;
  editable: ReturnType<typeof editableParameters>;
  generation: number;
  setInvalidRows: SetInvalidRows;
}) => {
  const custom = useSessionStore((state) => state.customBounds[mode.id]);
  const setBounds = useSessionStore((state) => state.setCustomBounds);
  const active = useSessionStore((state) => isFitActive(state.fit));
  const slopeTaken = useSessionStore((state) =>
    takesOffsetSlope(state.selection),
  );
  // The editor shows a mode of the loaded models, so the list is there.
  const modes = useModelModes() ?? [];

  return (
    <div className="flex flex-col gap-2">
      <div className="grid grid-cols-[3.5rem_1fr_1fr] gap-2 text-xs text-muted-foreground">
        <span />
        <span className="text-right">{text.boundLowerTitle}</span>
        <span className="text-right">{text.boundUpperTitle}</span>
      </div>
      {editable.map(({ parameter, bounds: defaults }) => (
        <BoundsRow
          key={`${mode.id}:${parameter.name}:${String(generation)}`}
          parameter={parameter}
          bounds={custom?.[parameter.name] ?? defaults}
          disabled={active}
          onChange={(bounds) => {
            setBounds(
              mode.id,
              parameter.name,
              storedBounds(bounds, defaults),
              modes,
            );
          }}
          onValidity={(invalid) => {
            setInvalidRows(withRow(parameter.name, invalid));
          }}
        />
      ))}
      {slopeTaken && (
        <OffsetSlopeField
          key={`${mode.id}:${String(generation)}`}
          onValidity={(invalid) => {
            setInvalidRows(withRow(SLOPE_ROW, invalid));
          }}
        />
      )}
    </div>
  );
};

const BoundsFooter = ({
  mode,
  presets,
  exploring,
  hasCustom,
  restart,
  done,
  onDone,
}: {
  mode: Mode;
  presets: readonly BoundsPreset[];
  exploring: boolean;
  hasCustom: boolean;
  /** Starts the rows again and moves focus to Done. */
  restart: () => void;
  done: RefObject<HTMLButtonElement | null>;
  onDone: () => void;
}) => {
  const setBounds = useSessionStore((state) => state.setCustomBounds);
  const clearBounds = useSessionStore((state) => state.clearCustomBounds);
  const active = useSessionStore((state) => isFitActive(state.fit));
  // The editor shows a mode of the loaded models, so the list is there.
  const modes = useModelModes() ?? [];

  return (
    <DialogFooter>
      {presets.length > 0 && !exploring && (
        <Button
          variant="ghost"
          disabled={active}
          onClick={() => {
            // Only bounds: start values, holds and multiplicities stay as they are.
            for (const { parameter, preset, defaults } of presets) {
              setBounds(
                mode.id,
                parameter.name,
                storedBounds(preset, defaults),
                modes,
              );
            }
            restart();
          }}
        >
          {text.explorationBounds}
        </Button>
      )}
      {hasCustom && (
        <Button
          variant="ghost"
          disabled={active}
          onClick={() => {
            clearBounds(mode.id, modes);
            // This button goes away now, and focus must not go with it.
            restart();
          }}
        >
          {text.defaultBounds}
        </Button>
      )}
      <Button ref={done} onClick={onDone}>
        {text.boundsDone}
      </Button>
    </DialogFooter>
  );
};

const useBoundsState = (mode: Mode, scattering: string | null) => {
  const custom = useSessionStore((state) => state.customBounds[mode.id]);
  const saved = useSessionStore((state) => state.parameters[mode.id]);
  const selection = useSessionStore((state) => state.selection);
  const editable = editableParameters(mode, scattering);
  const presets = boundsPresets(
    editable,
    parameterValues(mode, saved, selection),
  );

  return {
    editable,
    presets,
    exploring: isExploring(presets, custom),
    hasCustom: custom !== undefined && Object.keys(custom).length > 0,
  };
};

export const BoundsEditor = ({
  mode,
  scattering,
}: {
  mode: Mode;
  scattering: string | null;
}) => {
  const [open, setOpen] = useState(false);
  const gear = useRef<HTMLButtonElement>(null);
  // Focus comes back to the gear as the dialog closes, which is no reason to name it again.
  const refocusing = useRef(false);
  // Starts the rows again, as Default bounds also ends what was being typed.
  const [generation, setGeneration] = useState(0);
  // Rows that hold no valid bounds, which Done will not close on, so as not to drop them unsaid.
  const [invalidRows, setInvalidRows] = useState<ReadonlySet<string>>(
    new Set(),
  );
  const done = useRef<HTMLButtonElement>(null);
  const { editable, presets, exploring, hasCustom } = useBoundsState(
    mode,
    scattering,
  );

  if (editable.length === 0) {
    return null;
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        setInvalidRows(new Set());
      }}
    >
      <GearButton gear={gear} refocusing={refocusing} />
      <DialogContent
        closeLabel={text.closeBounds}
        // A click beside it is too easily made to close it on what was being typed.
        onInteractOutside={(event) => {
          event.preventDefault();
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          refocusing.current = true;
          gear.current?.focus();
          refocusing.current = false;
        }}
      >
        <DialogHeader>
          <DialogTitle>{text.boundsTitle}</DialogTitle>
          <DialogDescription>{text.boundsHint}</DialogDescription>
        </DialogHeader>
        {presets.length > 0 && (
          <p className="m-0 text-xs text-muted-foreground">
            <Subscripted text={text.explorationHint} />
          </p>
        )}
        <BoundsRows
          mode={mode}
          editable={editable}
          generation={generation}
          setInvalidRows={setInvalidRows}
        />
        <BoundsFooter
          mode={mode}
          presets={presets}
          exploring={exploring}
          hasCustom={hasCustom}
          restart={() => {
            setGeneration(generation + 1);
            setInvalidRows(new Set());
            done.current?.focus();
          }}
          done={done}
          onDone={() => {
            if (invalidRows.size === 0) {
              setOpen(false);
            }
          }}
        />
      </DialogContent>
    </Dialog>
  );
};
