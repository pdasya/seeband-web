import { InfoIcon } from "lucide-react";

import { FIT_MODEL_STRINGS } from "@entities/fit-model";
import { plainSubscripts, Subscripted } from "@shared/lib/subscripts";
import { Tooltip, TooltipContent, TooltipTrigger } from "@shared/ui/tooltip";

const { parameters: text } = FIT_MODEL_STRINGS;

export const ParameterHint = ({
  label,
  hintText,
  open,
  onOpenChange,
}: {
  label: string;
  hintText: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) => (
  // Hover and focus open it, and so does a tap, as a touch screen has no hover.
  <Tooltip open={open} onOpenChange={onOpenChange}>
    <TooltipTrigger asChild>
      <button
        type="button"
        aria-label={plainSubscripts(text.about(label))}
        onClick={(event) => {
          // The trigger would close it on a click.
          event.preventDefault();
          onOpenChange(true);
        }}
        className="-m-1 inline-flex size-6 items-center justify-center rounded-full text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50"
      >
        <InfoIcon className="size-3.5" aria-hidden="true" />
      </button>
    </TooltipTrigger>
    <TooltipContent className="max-w-64">
      <Subscripted text={hintText} />
    </TooltipContent>
  </Tooltip>
);
