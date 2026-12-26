import { isLegacyDpb } from "@entities/fit-model";
import { type SessionData } from "@entities/measurement";
import { type SessionState } from "@entities/session";
import type { Quantity } from "@shared/api";

export type FitSignConflict =
  "fit_negative_on_positive" | "fit_positive_on_negative";

/** A finished fit of bands of both types whose R_H has the other sign than the data's. */
const fitSignConflictOf = (state: SessionState): FitSignConflict | null => {
  const { fit } = state;

  if (
    fit.status !== "done" ||
    !fit.result.known_issues.includes("hall_sign_missed")
  ) {
    return null;
  }
  const values = state.data.hall?.measurement.values ?? [];
  const positive = values.filter((value) => value > 0).length;

  return positive * 2 >= values.length
    ? "fit_negative_on_positive"
    : "fit_positive_on_negative";
};

/** The last start estimate found R_H against the carrier type of the S still on screen, or the
 * last fit missed the sign of R_H. */
export const hallSignConflictOf = (
  state: SessionState,
  quantity: Quantity,
):
  | NonNullable<SessionState["hallSignConflict"]>["code"]
  | FitSignConflict
  | null => {
  const seen = state.hallSignConflict;

  if (quantity !== "hall" || isLegacyDpb(state.selection)) {
    return null;
  }

  return seen !== null &&
    seen.seebeck === state.data.seebeck?.measurement &&
    seen.hallTemperatures === state.data.hall?.measurement.temperature_k
    ? seen.code
    : fitSignConflictOf(state);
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
