import { CheckIcon, TriangleAlertIcon, UploadIcon } from "lucide-react";
import { type ReactNode } from "react";

import {
  hasOpenUnitDoubt,
  loadedAs,
  MEASUREMENT_STRINGS,
  sampleName,
  sessionMismatches,
  slotCheck,
} from "@entities/measurement";
import { type SessionState } from "@entities/session";
import { DemoTry } from "@features/load-demo";
import { QUANTITIES } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { Subscripted } from "@shared/lib/subscripts";
import { cn } from "@shared/lib/utils";
import { Tooltip, TooltipContent, TooltipTrigger } from "@shared/ui/tooltip";

const { data: text } = MEASUREMENT_STRINGS;

type Data = SessionState["data"];
type Quantity = (typeof QUANTITIES)[number];

const doubted = (data: Data, quantity: Quantity) =>
  hasOpenUnitDoubt(data[quantity]) ||
  slotCheck(quantity, data[quantity])?.unusual === true;

const LoadedMark = ({ anyLoaded }: { anyLoaded: boolean }) => (
  <span
    className={cn(
      "flex size-8 flex-none items-center justify-center rounded-md",
      anyLoaded
        ? "bg-success-background text-green-700 dark:text-green-300"
        : "bg-muted",
    )}
  >
    {anyLoaded ? (
      <CheckIcon className="size-4" aria-hidden="true" />
    ) : (
      <UploadIcon className="size-4" aria-hidden="true" />
    )}
  </span>
);

const SampleChip = ({
  sample,
}: {
  sample: NonNullable<ReturnType<typeof sampleName>>;
}) => (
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
);

const chipClass = (points: number | undefined, doubt: boolean) =>
  points === undefined
    ? "text-muted-foreground"
    : doubt
      ? "border-warning-border bg-warning-background text-warning-badge-foreground"
      : "border-success-border bg-success-background text-success-foreground";

const chipText = ({
  points,
  doubt,
  symbol,
}: {
  points: number | undefined;
  doubt: boolean;
  symbol: string;
}) =>
  points === undefined
    ? text.bar.notLoaded(symbol)
    : doubt
      ? text.bar.checkUnit(symbol)
      : text.bar.points(symbol, points);

const QuantityChip = ({
  data,
  quantity,
}: {
  data: Data;
  quantity: Quantity;
}) => {
  const points = data[quantity]?.measurement.points;
  const symbol =
    SHARED_STRINGS.data.quantities[loadedAs(quantity, data[quantity])].symbol;
  const doubt = points !== undefined && doubted(data, quantity);

  return (
    <li
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2.5 py-px text-xs font-medium",
        chipClass(points, doubt),
      )}
    >
      {doubt && <TriangleAlertIcon className="size-3" aria-hidden="true" />}
      <Subscripted text={chipText({ points, doubt, symbol })} />
    </li>
  );
};

const QuantityChips = ({ data }: { data: Data }) => (
  <ul className="m-0 flex list-none flex-wrap gap-1.5 p-0">
    {QUANTITIES.map((quantity) => (
      <QuantityChip key={quantity} data={data} quantity={quantity} />
    ))}
    {sessionMismatches(data).length > 0 && (
      <li className="inline-flex items-center gap-1 rounded-full border border-warning-border bg-warning-background px-2.5 py-px text-xs font-medium text-warning-badge-foreground">
        <TriangleAlertIcon className="size-3" aria-hidden="true" />
        {text.bar.checkTemperature}
      </li>
    )}
  </ul>
);

/** The Data block folded to one row: what is loaded, and the buttons. */
export const FoldedBar = ({
  data,
  openSession,
  toggle,
}: {
  data: Data;
  openSession: ReactNode;
  toggle: ReactNode;
}) => {
  const anyLoaded = QUANTITIES.some((quantity) => data[quantity] !== undefined);
  const sample = sampleName(data);

  return (
    <section
      aria-label={text.title}
      className="flex min-h-[64px] flex-wrap items-center gap-x-3 gap-y-2 rounded-xl border bg-card px-3 py-2.5 shadow-card"
    >
      <LoadedMark anyLoaded={anyLoaded} />
      <span className="text-[13px] font-semibold">{text.title}</span>
      {/*
        The sample and the chips share the room left by the buttons. The sample's box starts
        at no width, so it never pushes the bar onto a second row: it takes what is free,
        up to its own width and 240 px, cut with "…", and shows in full on hover or focus.
      */}
      <div className="flex min-w-0 basis-full flex-wrap items-center gap-x-3 gap-y-2 md:flex-[1_1_0%]">
        {sample !== null && <SampleChip sample={sample} />}
        <QuantityChips data={data} />
      </div>
      <DemoTry />
      {openSession}
      {toggle}
    </section>
  );
};
