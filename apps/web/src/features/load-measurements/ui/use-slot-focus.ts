import { useEffect, useRef } from "react";

import type { Role, SessionData } from "@entities/measurement";

import type { UploadState } from "../model/use-file-upload";

const isSettling = (state: UploadState): boolean =>
  state.status === "loading" || (state.status === "choose" && state.applying);

/**
 * Focus returns to the slot's control when a slot changes. It holds the slot from when the change
 * began: the store may render first, and focus must not move then, as its control is still there.
 * A unit select waits while the file is read again, which takes focus from it, so it comes back.
 */
export const useSlotFocus = (
  state: UploadState,
  data: SessionData | undefined,
) => {
  const input = useRef<HTMLInputElement>(null);
  const removeButton = useRef<HTMLButtonElement>(null);
  const firstSelect = useRef<HTMLButtonElement>(null);
  const keepFocus = useRef<{
    state: UploadState;
    data: SessionData | undefined;
  } | null>(null);
  const keepFocusIf = (changing: boolean) => {
    keepFocus.current = changing ? { state, data } : null;
  };
  const unitSelects = useRef<Partial<Record<Role, HTMLButtonElement | null>>>(
    {},
  );
  const unitFocus = useRef<Role | null>(null);
  const rereading = state.status === "idle" && state.rereading === true;

  const returnFocus = () => {
    const before = keepFocus.current;
    const changed =
      before !== null && (before.state !== state || before.data !== data);

    if (changed && !isSettling(state)) {
      keepFocus.current = null;
      (input.current ?? firstSelect.current ?? removeButton.current)?.focus();
    }
  };
  const returnUnitFocus = () => {
    if (unitFocus.current !== null && !rereading) {
      unitSelects.current[unitFocus.current]?.focus();
      unitFocus.current = null;
    }
  };

  useEffect(() => {
    returnFocus();
    returnUnitFocus();
  });

  return {
    input,
    removeButton,
    firstSelect,
    keepFocusIf,
    unitSelects,
    focusUnitAfter: (role: Role) => {
      unitFocus.current = role;
    },
    rereading,
  };
};
