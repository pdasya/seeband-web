import { Subscripted } from "@shared/lib/subscripts";
import { Badge } from "@shared/ui/badge";

import { notDescribedText } from "../lib/engine-summary";
import type { FitState } from "../model/store";

/** Beside the status of a fit, which says how the solver ended and not whether the curves fit. */
export const NotDescribedBadge = ({
  fit,
  className,
}: {
  fit: FitState;
  className?: string;
}) => {
  const text = notDescribedText(fit);

  return text === null ? null : (
    <Badge variant="warning" className={className}>
      <Subscripted text={text} />
    </Badge>
  );
};
