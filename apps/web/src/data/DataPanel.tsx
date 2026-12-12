import { CheckIcon, InfoIcon } from "lucide-react";
import { useEffect, useId, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";

import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { DemoNotice, DemoTry } from "@/data/DemoNotice";
import { FileSlot } from "@/data/FileSlot";
import { InterpolationSwitch } from "@/data/InterpolationSwitch";
import { SessionOpen } from "@/data/SessionOpen";
import { SingleFilePanel } from "@/data/SingleFilePanel";
import { TemperatureRangeWarning } from "@/data/TemperatureRangeWarning";
import { QUANTITIES, useSessionStore, type DataMode } from "@/session/store";
import { STRINGS } from "@/strings";

/** A file dropped just beside a slot would otherwise open in the tab, and lose the session.
 * Text is left alone, as a drop into a field is useful. */
function useNoDropOutsideSlots() {
  useEffect(() => {
    const prevent = (event: DragEvent) => {
      if (event.dataTransfer?.types.includes("Files") === true) {
        event.preventDefault();
      }
    };
    window.addEventListener("dragover", prevent);
    window.addEventListener("drop", prevent);
    return () => {
      window.removeEventListener("dragover", prevent);
      window.removeEventListener("drop", prevent);
    };
  }, []);
}

export function DataPanel({
  action,
  onFinish,
}: {
  action?: ReactNode;
  /** Folds the block as Hide does, once the data are in. */
  onFinish?: () => void;
}) {
  useNoDropOutsideSlots();
  const { data } = STRINGS;
  const mode = useSessionStore((state) => state.dataMode);
  const setMode = useSessionStore((state) => state.setDataMode);
  const anyLoaded = useSessionStore((state) =>
    QUANTITIES.some((quantity) => state.data[quantity] !== undefined),
  );
  const hintId = useId();
  return (
    <SessionOpen>
      {(openSession, sessionDetails) => (
        <section
          aria-labelledby="data-title"
          className="rounded-xl border bg-card shadow-card"
        >
          <div className="flex flex-col gap-3 p-5">
            <Tabs
              value={mode}
              onValueChange={(value) => {
                setMode(value as DataMode);
              }}
              className="gap-3"
            >
              {/* One line: the title, the source of the data, and what acts on the whole block. */}
              <div className="flex flex-wrap items-center gap-2">
                <h2
                  id="data-title"
                  className="m-0 text-base font-semibold tracking-[-0.01em]"
                >
                  {data.title}
                </h2>
                <Tooltip>
                  <TooltipTrigger asChild>
                    <button
                      type="button"
                      aria-label={data.unitsHint}
                      className="-ml-1 inline-flex size-6 items-center justify-center rounded-full text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50"
                    >
                      <InfoIcon className="size-3.5" aria-hidden="true" />
                    </button>
                  </TooltipTrigger>
                  <TooltipContent className="max-w-64">
                    {data.unitsHint}
                  </TooltipContent>
                </Tooltip>
                <TabsList className="h-8" aria-label={data.source.label}>
                  <TabsTrigger value="separate" className="px-2.5 text-xs">
                    {data.source.separate}
                  </TabsTrigger>
                  <TabsTrigger value="single" className="px-2.5 text-xs">
                    {data.source.single}
                  </TabsTrigger>
                </TabsList>
                <div className="ml-auto flex flex-wrap items-center gap-1.5">
                  <DemoTry />
                  {openSession}
                  {action}
                </div>
              </div>
              <TabsContent
                value="separate"
                className="grid grid-cols-1 items-stretch gap-2 md:grid-cols-3"
              >
                <FileSlot quantity="seebeck" />
                <FileSlot quantity="resistivity" />
                <FileSlot quantity="hall" />
                <TemperatureRangeWarning className="md:col-span-3" />
              </TabsContent>
              <TabsContent value="single">
                <SingleFilePanel />
              </TabsContent>
            </Tabs>
            <DemoNotice />
            {sessionDetails}
            <InterpolationSwitch
              trail={
                onFinish !== undefined && (
                  <div className="ml-auto flex items-center gap-2">
                    {!anyLoaded && (
                      <span
                        id={hintId}
                        className="text-xs text-muted-foreground"
                      >
                        {data.finishNeedsData}
                      </span>
                    )}
                    {/* Unit warnings do not stop it: they stay on the slots and the folded row. */}
                    <Button
                      size="sm"
                      className="h-8 text-[13px]"
                      disabled={!anyLoaded}
                      aria-describedby={anyLoaded ? undefined : hintId}
                      onClick={onFinish}
                    >
                      <CheckIcon aria-hidden="true" />
                      {data.finish}
                    </Button>
                  </div>
                )
              }
            />
          </div>
        </section>
      )}
    </SessionOpen>
  );
}
