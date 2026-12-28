import { LoaderCircleIcon } from "lucide-react";
import { memo, type RefObject } from "react";

import {
  CHART_TABS,
  type ChartTab,
  SESSION_STRINGS,
  useSessionStore,
} from "@entities/session";
import { Subscripted } from "@shared/lib/subscripts";
import { cn } from "@shared/lib/utils";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@shared/ui/select";
import { SaveImageButton } from "@shared/ui/transport-chart";

import { SweepTemperatureField } from "./sweep-temperature-field";

const { chart: text } = SESSION_STRINGS;

const TabSelectView = ({ index, tab }: { index: number; tab: ChartTab }) => {
  const setPanel = useSessionStore((state) => state.setChartPanel);

  return (
    <Select
      value={tab}
      onValueChange={(value) => {
        setPanel(index, value as ChartTab);
      }}
    >
      <SelectTrigger
        size="sm"
        className="flex-none font-semibold"
        aria-label={text.panelSelect(index + 1)}
      >
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {CHART_TABS.map((option) => (
          <SelectItem key={option} value={option}>
            <Subscripted text={text.tabs[option]} />
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
};

// Its closed list still renders an item per tab, so a chart's new curves must not render it.
const TabSelect = memo(TabSelectView);

/**
 * In the head, so a chart keeps its height while it waits. It keeps the room of its word while
 * empty, so that its coming and going moves nothing beside it.
 */
const BusyStatus = ({
  sweepTab,
  busy,
}: {
  sweepTab: boolean;
  busy: boolean;
}) =>
  sweepTab ? (
    // Beside a temperature field, a mark the size of an icon, so that the head fits on one line;
    // the word is for a screen reader.
    <span role="status" className="inline-flex size-4 flex-none">
      {busy && (
        <>
          <LoaderCircleIcon
            aria-hidden="true"
            className="size-4 animate-spin"
          />
          <span className="sr-only">{text.updating}</span>
        </>
      )}
    </span>
  ) : (
    <span
      role="status"
      className="inline-block min-w-[4.25rem] flex-none text-right"
    >
      {busy ? text.updating : ""}
    </span>
  );

/**
 * One line, whatever it says, so the chart below never moves. Only a chart too narrow for its
 * temperature field takes a second line for its right end.
 */
export const ChartPanelHead = ({
  index,
  tab,
  sweepTab,
  busy,
  sweepTemperatureK,
  saveImage,
}: {
  index: number;
  tab: ChartTab;
  sweepTab: boolean;
  busy: boolean;
  sweepTemperatureK: number;
  /** Null while the chart has nothing to save. */
  saveImage: {
    plotRef: RefObject<HTMLDivElement | null>;
    sample: string | null;
    disabled: boolean;
  } | null;
}) => (
  <div
    className={cn("flex min-w-0 items-center gap-2", sweepTab && "flex-wrap")}
  >
    <TabSelect index={index} tab={tab} />
    <div
      className={cn(
        "ml-auto flex items-center gap-2 text-xs whitespace-nowrap text-muted-foreground",
        sweepTab ? "flex-none" : "min-w-0",
      )}
    >
      <BusyStatus sweepTab={sweepTab} busy={busy} />
      {sweepTab && (
        <SweepTemperatureField
          key={sweepTemperatureK}
          temperatureK={sweepTemperatureK}
        />
      )}
      {saveImage !== null && (
        <SaveImageButton
          plotRef={saveImage.plotRef}
          name={text.tabs[tab]}
          sample={saveImage.sample}
          disabled={saveImage.disabled}
        />
      )}
    </div>
  </div>
);
