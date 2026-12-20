import {
  CheckIcon,
  ChevronDownIcon,
  TriangleAlertIcon,
  UploadIcon,
} from "lucide-react";
import { type RefObject, useEffect, useRef, useState } from "react";

import { fitModeOf } from "@entities/fit-model";
import {
  hasOpenUnitDoubt,
  loadedAs,
  MEASUREMENT_STRINGS,
  sampleName,
  sessionMismatches,
  slotCheck,
} from "@entities/measurement";
import { readsFiles, useModels, useSessionStore } from "@entities/session";
import { DemoTry } from "@features/load-demo";
import { SessionOpen } from "@features/open-session";
import { QUANTITIES } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { Subscripted } from "@shared/lib/subscripts";
import { cn } from "@shared/lib/utils";
import { Button } from "@shared/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@shared/ui/tooltip";

import { DataPanel } from "./data-panel";

const { data: text } = MEASUREMENT_STRINGS;

// Whether the Data block is open, as the user left it: a preference of this browser only, never
// any data.
const OPEN_KEY = "seeband:data-open";

const storedOpen = (): boolean | null => {
  try {
    const value = localStorage.getItem(OPEN_KEY);

    return value === null ? null : value === "true";
  } catch {
    // Storage can be blocked, as in a private window: the block then opens as it would.
    return null;
  }
};

const storeOpen = (open: boolean) => {
  try {
    localStorage.setItem(OPEN_KEY, String(open));
  } catch {
    // Not kept, as above; the block still works.
  }
};

export const DataBar = () => {
  const { data: models } = useModels();
  const data = useSessionStore((state) => state.data);
  const selection = useSessionStore((state) => state.selection);
  const reading = useSessionStore(readsFiles);
  const dataMode = useSessionStore((state) => state.dataMode);
  const mode = fitModeOf(
    models?.models.find(({ id }) => id === selection.model),
    selection.fitMode,
  );
  // Tables and unconfirmed units hold it open, as a user must check them; °C-like T ranges are only
  // a hint.
  const complete =
    dataMode === "separate" &&
    mode !== undefined &&
    !reading &&
    mode.quantities.every((quantity) => data[quantity] !== undefined) &&
    !QUANTITIES.some((quantity) => hasOpenUnitDoubt(data[quantity]));

  const [open, setOpen] = useState(() => storedOpen() ?? !complete);
  const choose = (next: boolean) => {
    setOpen(next);
    storeOpen(next);
  };
  // Data a user has just entered stay in view, so the panel folds only on Hide. It opens again as
  // the data stop being complete, as a user then needs them.
  const [wasComplete, setWasComplete] = useState(complete);

  if (wasComplete !== complete) {
    setWasComplete(complete);

    if (!complete) {
      setOpen(true);
    }
  }

  // Details and Hide are two buttons, so a press moves focus to the one that takes its place.
  const panelToggle = useRef<HTMLButtonElement>(null);
  const barToggle = useRef<HTMLButtonElement>(null);
  const pressed = useRef(false);
  useEffect(() => {
    if (pressed.current) {
      pressed.current = false;
      (open ? panelToggle : barToggle).current?.focus();
    }
  }, [open]);

  const toggle = (ref: RefObject<HTMLButtonElement | null>) => (
    <Button
      ref={ref}
      variant="secondary"
      size="sm"
      aria-expanded={open}
      onClick={() => {
        pressed.current = true;
        choose(!open);
      }}
    >
      {open ? text.bar.hide : text.bar.details}
      <ChevronDownIcon
        aria-hidden="true"
        className={open ? "rotate-180" : undefined}
      />
    </Button>
  );

  const doubted = (quantity: (typeof QUANTITIES)[number]) =>
    hasOpenUnitDoubt(data[quantity]) ||
    slotCheck(quantity, data[quantity])?.unusual === true;
  const temperatureHint = sessionMismatches(data).length > 0;
  const anyLoaded = QUANTITIES.some((quantity) => data[quantity] !== undefined);
  const sample = sampleName(data);

  return (
    <SessionOpen>
      {(openSession, sessionDetails) => (
        <>
          <div hidden={!open}>
            <DataPanel
              openSession={openSession}
              action={toggle(panelToggle)}
              onFinish={() => {
                // As Hide does, so focus lands on Show in the folded row.
                pressed.current = true;
                choose(false);
              }}
            />
          </div>
          {!open && (
            <section
              aria-label={text.title}
              className="flex min-h-[64px] flex-wrap items-center gap-x-3 gap-y-2 rounded-xl border bg-card px-3 py-2.5 shadow-card"
            >
              <span
                className={cn(
                  "flex size-8 flex-none items-center justify-center rounded-md",
                  anyLoaded ? "bg-green-50 text-green-700" : "bg-muted",
                )}
              >
                {anyLoaded ? (
                  <CheckIcon className="size-4" aria-hidden="true" />
                ) : (
                  <UploadIcon className="size-4" aria-hidden="true" />
                )}
              </span>
              <span className="text-[13px] font-semibold">{text.title}</span>
              {/*
                The sample and the chips share the room left by the buttons. The sample's box starts
                at no width, so it never pushes the bar onto a second row: it takes what is free,
                up to its own width and 240 px, cut with "…", and shows in full on hover or focus.
              */}
              <div className="flex min-w-0 basis-full flex-wrap items-center gap-x-3 gap-y-2 md:flex-[1_1_0%]">
                {sample !== null && (
                  <span className="flex min-w-12 max-w-max flex-[1_1_100%] md:flex-[1_1_0%]">
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <span
                          tabIndex={0}
                          className="block min-w-0 max-w-[240px] truncate rounded-md border bg-muted px-2 py-px text-xs font-medium text-foreground/80"
                        >
                          <span className="sr-only">{text.bar.sample}</span>
                          {sample.name}
                        </span>
                      </TooltipTrigger>
                      <TooltipContent className="whitespace-pre-line">
                        {sample.full}
                      </TooltipContent>
                    </Tooltip>
                  </span>
                )}
                <ul className="m-0 flex list-none flex-wrap gap-1.5 p-0">
                  {QUANTITIES.map((quantity) => {
                    const points = data[quantity]?.measurement.points;
                    const symbol =
                      SHARED_STRINGS.data.quantities[
                        loadedAs(quantity, data[quantity])
                      ].symbol;
                    const doubt = points !== undefined && doubted(quantity);

                    return (
                      <li
                        key={quantity}
                        className={cn(
                          "inline-flex items-center gap-1 rounded-full border px-2.5 py-px text-xs font-medium",
                          points === undefined
                            ? "text-muted-foreground"
                            : doubt
                              ? "border-warning-border bg-warning-background text-warning-badge-foreground"
                              : "border-green-200 bg-green-50 text-green-800",
                        )}
                      >
                        {doubt && (
                          <TriangleAlertIcon
                            className="size-3"
                            aria-hidden="true"
                          />
                        )}
                        <Subscripted
                          text={
                            points === undefined
                              ? text.bar.notLoaded(symbol)
                              : doubt
                                ? text.bar.checkUnit(symbol)
                                : text.bar.points(symbol, points)
                          }
                        />
                      </li>
                    );
                  })}
                  {temperatureHint && (
                    <li className="inline-flex items-center gap-1 rounded-full border border-warning-border bg-warning-background px-2.5 py-px text-xs font-medium text-warning-badge-foreground">
                      <TriangleAlertIcon
                        className="size-3"
                        aria-hidden="true"
                      />
                      {text.bar.checkTemperature}
                    </li>
                  )}
                </ul>
              </div>
              <DemoTry />
              {openSession}
              {toggle(barToggle)}
            </section>
          )}
          {/* In one place, open or folded, so its notes are not built again when it folds. */}
          {sessionDetails}
        </>
      )}
    </SessionOpen>
  );
};
