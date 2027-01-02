import { ActivityIcon } from "lucide-react";
import { memo, useId } from "react";

import { SESSION_STRINGS } from "@entities/session";
import { useFitControl, useGuess } from "@features/fit";

import { FitActions, FitMessages, FitStatusBadge } from "./fit-controls";

const FitPanelView = () => {
  const titleId = useId();
  const control = useFitControl();
  const guess = useGuess();

  return (
    <section
      aria-labelledby={titleId}
      className="flex flex-wrap items-center gap-x-3.5 gap-y-2 min-h-[64px] rounded-xl border bg-card px-3 py-2.5 shadow-card"
    >
      <span className="flex size-8 flex-none items-center justify-center rounded-md bg-muted">
        <ActivityIcon className="size-4" aria-hidden="true" />
      </span>
      {/* It takes what the buttons leave and cuts off past it, so a growing status never pushes
          the buttons to a line of their own; a phone always gives them one. Digits keep one width
          as the iteration counts up. */}
      <div className="flex min-w-0 flex-1 basis-0 max-sm:basis-[calc(100%-46px)] items-center gap-x-2.5 overflow-hidden whitespace-nowrap tabular-nums">
        <h1 id={titleId} className="m-0 text-[13px] font-semibold">
          {SESSION_STRINGS.fit.panelTitle}
        </h1>
        <FitStatusBadge control={control} guess={guess} />
      </div>
      <div className="ml-auto flex flex-none gap-2">
        <FitActions control={control} guess={guess} />
      </div>
      {/* What the buttons say, under them; nothing at all while they say nothing. Its live regions
          stay in the page, empty, so it takes back the row's gap instead of being hidden. */}
      <div className="flex basis-full flex-col gap-2 empty:hidden [&:not(:has(*:not(:empty)))]:absolute">
        <FitMessages control={control} guess={guess} />
      </div>
    </section>
  );
};

export const FitPanel = memo(FitPanelView);
