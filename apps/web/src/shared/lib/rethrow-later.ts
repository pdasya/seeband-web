/**
 * Raises `error` after the current task, so that it still reaches the console and the feedback
 * recorder while the loop that caught it goes on with its other callbacks.
 */
export const rethrowLater = (error: unknown): void => {
  queueMicrotask(() => {
    throw error;
  });
};
