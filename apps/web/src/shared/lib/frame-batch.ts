export interface FrameBatch<Item> {
  push: (item: Item) => void;
  /** Applies what waits at once, as before a step that must come after it. */
  flush: () => void;
}

// A hidden tab has no frames, and what waits must still come in.
const HIDDEN_TAB_MS = 100;

/**
 * Applies the items that come in one frame together, in their order, at the next frame: each
 * applied alone would render the page once more in the same frame.
 */
export const createFrameBatch = <Item>(
  apply: (items: readonly Item[]) => void,
): FrameBatch<Item> => {
  const state = {
    items: [] as Item[],
    frame: null as number | null,
    timer: null as ReturnType<typeof setTimeout> | null,
  };
  const flush = () => {
    if (state.frame !== null) {
      cancelAnimationFrame(state.frame);
      state.frame = null;
    }

    if (state.timer !== null) {
      clearTimeout(state.timer);
      state.timer = null;
    }
    const { items } = state;
    state.items = [];

    if (items.length > 0) {
      apply(items);
    }
  };

  return {
    push: (item) => {
      state.items.push(item);

      if (state.frame === null) {
        state.frame = requestAnimationFrame(flush);
        state.timer = setTimeout(flush, HIDDEN_TAB_MS);
      }
    },
    flush,
  };
};
