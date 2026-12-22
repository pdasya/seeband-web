import { createContext, type ReactNode, use } from "react";

import { type LiveCurves, useLiveCurves } from "../api/use-live-curves";

const LiveCurvesContext = createContext<LiveCurves | null>(null);

/**
 * Asks for the curves once for all inside it. Only what reads them renders again when an answer
 * comes, not the page around them.
 */
export const LiveCurvesProvider = ({ children }: { children: ReactNode }) => (
  <LiveCurvesContext value={useLiveCurves()}>{children}</LiveCurvesContext>
);

export const useProvidedLiveCurves = (): LiveCurves => {
  const live = use(LiveCurvesContext);

  if (live === null) {
    throw new Error("useProvidedLiveCurves needs a LiveCurvesProvider");
  }

  return live;
};
