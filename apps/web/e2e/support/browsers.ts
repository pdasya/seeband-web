/** How each browser names a request the page aborted: Chromium, Firefox and WebKit, in order. */
export const ABORTED = /net::ERR_ABORTED|NS_BINDING_ABORTED|cancelled/;

/**
 * The key that moves focus to the next control. WebKit on macOS, like Safari by default, moves Tab
 * between text fields only, and Alt+Tab to every control.
 */
export const nextControlKey = (browserName: string): string =>
  browserName === "webkit" && process.platform === "darwin" ? "Alt+Tab" : "Tab";
