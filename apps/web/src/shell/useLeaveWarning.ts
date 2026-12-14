import { useEffect } from "react";

import { holdsFiles, useSessionStore } from "@/session/store";

/**
 * The tab keeps its session (`useTabSession`), so a reload or a move to the site's pages loses
 * nothing. Where the tab cannot keep it, as with storage blocked or full, files live in memory only,
 * and the browser asks first, in its own words, as a page cannot set the text.
 */
export function useLeaveWarning(kept: boolean) {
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
}
