import { type ReactElement } from "react";

import { Tooltip, TooltipContent, TooltipTrigger } from "@shared/ui/tooltip";

/** A control that explains on hover or focus why it does nothing, as a disabled one takes neither. */
export const Explained = ({
  reason,
  children,
}: {
  reason: string | null;
  children: ReactElement;
}) => {
  if (reason === null) {
    return children;
  }

  return (
    <Tooltip>
      <TooltipTrigger asChild>{children}</TooltipTrigger>
      <TooltipContent>{reason}</TooltipContent>
    </Tooltip>
  );
};
