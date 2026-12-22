import { useSessionStore } from "@entities/session";

/** The parts of the session the results page reads, each on its own selector. */
export const useResultSession = () => {
  const selection = useSessionStore((state) => state.selection);
  const parameters = useSessionStore((state) => state.parameters);
  const data = useSessionStore((state) => state.data);
  const fit = useSessionStore((state) => state.fit);
  const customBounds = useSessionStore((state) => state.customBounds);
  const held = useSessionStore((state) => state.held);
  const interpolation = useSessionStore((state) => state.interpolation);
  const runs = useSessionStore((state) => state.runs);
  const numericalStart = useSessionStore((state) => state.fitStartNumerical);
  const startNet = useSessionStore((state) => state.fitStartNet);

  return {
    selection,
    parameters,
    data,
    fit,
    customBounds,
    held,
    interpolation,
    runs,
    numericalStart,
    startNet,
  };
};
