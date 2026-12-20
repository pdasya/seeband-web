import { SettingsIcon } from "lucide-react";
import { useRef, useState } from "react";

import { isFitActive, useSessionStore } from "@session/store";
import type { FitModeDescription } from "@shared/api";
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
import { STRINGS } from "@strings";

import { BoundsRow } from "./bounds-row";
import {
  editableParameters,
  explorationBounds,
  parameterValues,
} from "./parameters";

const { parameters: text } = STRINGS;

export function BoundsEditor({
  mode,
  scattering,
}: {
  mode: FitModeDescription;
  scattering: string | null;
}) {
  const [open, setOpen] = useState(false);
  const [tipOpen, setTipOpen] = useState(false);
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
  const custom = useSessionStore((state) => state.customBounds[mode.id]);
  const setBounds = useSessionStore((state) => state.setCustomBounds);
  const clearBounds = useSessionStore((state) => state.clearCustomBounds);
  const active = useSessionStore((state) => isFitActive(state.fit));
  const saved = useSessionStore((state) => state.parameters[mode.id]);
  const selection = useSessionStore((state) => state.selection);
  const editable = editableParameters(mode, scattering);
  const hasCustom = custom !== undefined && Object.keys(custom).length > 0;
  // The preset of each row, on the branch of the start where it bounds a signed mass.
  const starts = parameterValues(mode, saved, selection);
  const presets = editable.flatMap(({ parameter, bounds: defaults }) => {
    const preset = explorationBounds(
      parameter,
      starts[parameter.name] ?? parameter.core_range.default,
    );

    return preset === null ? [] : [{ parameter, preset, defaults }];
  });
  const isExploring =
    presets.length > 0 &&
    presets.every(({ parameter, preset, defaults }) => {
      // A preset equal to the defaults is stored as no custom bounds.
      const bounds = custom?.[parameter.name] ?? defaults;

      return bounds.lower === preset.lower && bounds.upper === preset.upper;
    });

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
                const same =
                  bounds.lower === defaults.lower &&
                  bounds.upper === defaults.upper;
                setBounds(mode.id, parameter.name, same ? null : bounds);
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
          ))}
        </div>
        <DialogFooter>
          {presets.length > 0 && !isExploring && (
            <Button
              variant="ghost"
              disabled={active}
              onClick={() => {
                // Only bounds: start values, holds and multiplicities stay as they are.
                for (const { parameter, preset, defaults } of presets) {
                  const same =
                    preset.lower === defaults.lower &&
                    preset.upper === defaults.upper;
                  setBounds(mode.id, parameter.name, same ? null : preset);
                }
                setGeneration(generation + 1);
                setInvalidRows(new Set());
                done.current?.focus();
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
                clearBounds(mode.id);
                setGeneration(generation + 1);
                setInvalidRows(new Set());
                // This button goes away now, and focus must not go with it.
                done.current?.focus();
              }}
            >
              {text.defaultBounds}
            </Button>
          )}
          <Button
            ref={done}
            onClick={() => {
              if (invalidRows.size === 0) {
                setOpen(false);
              }
            }}
          >
            {text.boundsDone}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
