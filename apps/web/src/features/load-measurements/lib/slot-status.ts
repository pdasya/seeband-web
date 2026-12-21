import { isLegacyDpb } from "@entities/fit-model";
import { type SessionData } from "@entities/measurement";
import { type SessionState } from "@entities/session";
import type { Quantity } from "@shared/api";

/** The last start estimate found R_H against the carrier type of the S still on screen. */
export const hallSignConflictOf = (
  state: SessionState,
  quantity: Quantity,
): NonNullable<SessionState["hallSignConflict"]>["code"] | null => {
  const seen = state.hallSignConflict;

  return quantity === "hall" &&
    seen !== null &&
    !isLegacyDpb(state.selection) &&
    seen.seebeck === state.data.seebeck?.measurement &&
    seen.hallTemperatures === state.data.hall?.measurement.temperature_k
    ? seen.code
    : null;
};

type SlotState =
  | { status: "idle"; rereading?: boolean }
  | { status: "loading"; name: string }
  | { status: "failed"; name: string }
  | { status: "choose"; name: string };

/** Always there, as a screen reader may not read out a live region that arrives filled. */
export const slotAnnouncement = ({
  state,
  data,
  title,
  texts,
}: {
  state: SlotState;
  data: SessionData | undefined;
  title: string;
  texts: {
    reading: string;
    noHeaderQuestion: string;
    loaded: (data: SessionData) => string;
  };
}): string => {
  if (state.status === "loading") {
    return `${state.name}: ${texts.reading}`;
  }

  if (state.status === "choose") {
    return `${state.name}: ${texts.noHeaderQuestion}`;
  }

  if (state.status === "idle" && state.rereading === true) {
    return `${title}: ${texts.reading}`;
  }

  return data === undefined ? "" : `${title}: ${texts.loaded(data)}`;
};
