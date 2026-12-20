import { useEffect } from "react";

import { holdsFiles, useSessionStore } from "@entities/session";

/**
 * Only where the tab cannot keep its session, as with storage blocked or full; the browser words
 * the prompt.
 */
export const useLeaveWarning = (kept: boolean) => {
  const warn = useSessionStore(holdsFiles) && !kept;

  useEffect(() => {
    if (!warn) {
      return undefined;
    }
    const ask = (event: BeforeUnloadEvent) => {
      event.preventDefault();
    };
    window.addEventListener("beforeunload", ask);

    return () => {
      window.removeEventListener("beforeunload", ask);
    };
  }, [warn]);
};
