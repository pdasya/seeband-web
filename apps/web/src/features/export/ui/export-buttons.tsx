import { DownloadIcon, SaveIcon } from "lucide-react";
import { useId, useState } from "react";

import { SESSION_STRINGS } from "@entities/session";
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
import { RadioGroup, RadioGroupItem } from "@shared/ui/radio-group";
import { Switch } from "@shared/ui/switch";
import { Tooltip, TooltipContent, TooltipTrigger } from "@shared/ui/tooltip";

import type { useExport } from "../model/use-export";

const { export: text } = SESSION_STRINGS;

interface Format {
  id: string;
  label: string;
  text: string;
  download: (full: boolean) => Promise<void>;
  alwaysFull?: boolean;
}

const FormatChoices = ({
  id,
  formats,
  chosen,
  onChoose,
}: {
  id: string;
  formats: readonly Format[];
  chosen: string;
  onChoose: (id: string) => void;
}) => (
  <RadioGroup aria-label={text.format} value={chosen} onValueChange={onChoose}>
    {formats.map((format) => (
      <div key={format.id} className="flex items-start gap-3">
        <RadioGroupItem
          id={`${id}-${format.id}`}
          value={format.id}
          aria-describedby={`${id}-${format.id}-text`}
          className="mt-0.5"
        />
        <label htmlFor={`${id}-${format.id}`} className="flex flex-col">
          <span className="text-sm font-medium">{format.label}</span>
          <span
            id={`${id}-${format.id}-text`}
            className="text-xs text-muted-foreground"
          >
            {format.text}
          </span>
        </label>
      </div>
    ))}
  </RadioGroup>
);

const FullSwitch = ({
  id,
  forced,
  full,
  fullHint,
  onFull,
}: {
  id: string;
  forced: boolean;
  full: boolean;
  fullHint: string;
  onFull: (full: boolean) => void;
}) => (
  <Tooltip>
    <TooltipTrigger asChild>
      <div className="flex w-fit items-center gap-2">
        <Switch
          id={`${id}-full`}
          checked={forced || full}
          // Still focusable, so that its hint says why a ZIP is always full.
          aria-disabled={forced}
          className={forced ? "cursor-not-allowed opacity-50" : undefined}
          onCheckedChange={(on) => {
            if (!forced) {
              onFull(on);
            }
          }}
          aria-describedby={`${id}-full-hint`}
        />
        <label
          htmlFor={`${id}-full`}
          className={`text-sm${forced ? " text-muted-foreground" : ""}`}
        >
          {text.full}
        </label>
        <span id={`${id}-full-hint`} className="sr-only">
          {fullHint}
        </span>
      </div>
    </TooltipTrigger>
    <TooltipContent side="right" className="max-w-xs">
      {fullHint}
    </TooltipContent>
  </Tooltip>
);

const FormatDialog = ({
  title,
  description,
  formats,
  fullHint,
  busy,
}: {
  title: string;
  description: string;
  formats: readonly [Format, ...Format[]];
  fullHint: string;
  busy: boolean;
}) => {
  const [open, setOpen] = useState(false);
  const [chosen, setChosen] = useState(formats[0].id);
  const [full, setFull] = useState(false);
  const id = useId();
  const format = formats.find(({ id: format }) => format === chosen);
  const forced = format?.alwaysFull === true;

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="outline" disabled={busy}>
          <DownloadIcon aria-hidden="true" />
          {title}
        </Button>
      </DialogTrigger>
      <DialogContent closeLabel={text.close}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        <FormatChoices
          id={id}
          formats={formats}
          chosen={chosen}
          onChoose={setChosen}
        />
        <FullSwitch
          id={id}
          forced={forced}
          full={full}
          fullHint={fullHint}
          onFull={setFull}
        />
        <DialogFooter>
          <Button
            disabled={busy}
            onClick={() => {
              setOpen(false);
              void format?.download(forced || full);
            }}
          >
            <DownloadIcon aria-hidden="true" />
            {text.download}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

export const ExportButtons = ({
  exporter,
}: {
  exporter: ReturnType<typeof useExport>;
}) => {
  const { busy } = exporter;

  return (
    <>
      <FormatDialog
        title={text.data}
        description={text.dialogText}
        busy={busy}
        formats={[
          { id: "text", ...text.formats.data, download: exporter.data },
          { id: "csv", ...text.formats.csv, download: exporter.csv },
          {
            id: "zip",
            ...text.formats.zip,
            download: exporter.zip,
            alwaysFull: true,
          },
        ]}
        fullHint={text.fullHint.data}
      />
      <FormatDialog
        title={text.parameters}
        description={text.parametersDialogText}
        busy={busy}
        formats={[
          {
            id: "text",
            ...text.parameterFormats.data,
            download: exporter.parameters,
          },
          {
            id: "csv",
            ...text.parameterFormats.csv,
            download: exporter.parametersCsv,
          },
        ]}
        fullHint={text.fullHint.parameters}
      />
      <Button
        variant="outline"
        disabled={busy}
        title={text.sessionHint}
        onClick={() => void exporter.session()}
      >
        <SaveIcon aria-hidden="true" />
        {text.session}
      </Button>
    </>
  );
};
