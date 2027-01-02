import { type MouseEvent, type ReactNode, useState } from "react";

import { Tooltip, TooltipContent, TooltipTrigger } from "./tooltip";

/** Text on hover or focus, and on a tap too, which a tooltip alone ignores. */
export const Hint = ({
  text,
  label,
  className,
  children,
}: {
  text: ReactNode;
  /** The button's name, where `children` is an icon. */
  label?: string;
  className?: string;
  children: ReactNode;
}) => {
  const [open, setOpen] = useState(false);
  const openOnTap = (event: MouseEvent) => {
    // Radix closes its tooltip on a click that is not handled.
    event.preventDefault();
    setOpen(true);
  };

  return (
    <Tooltip open={open} onOpenChange={setOpen}>
      <TooltipTrigger asChild>
        <button
          type="button"
          className={className}
          aria-label={label}
          onClick={openOnTap}
        >
          {children}
        </button>
      </TooltipTrigger>
      <TooltipContent className="max-w-80 text-left">{text}</TooltipContent>
    </Tooltip>
  );
};
