// Sets the theme's class on <html> before the first paint, from the key of
// packages/ui/src/theme/theme.ts, whose tests run this file. A classic script in <head>, from a
// file, as the Content-Security-Policy allows no inline script. The app's pages load it too.
/* global window, document */
(() => {
  let choice = null;
  try {
    choice = window.localStorage.getItem("seeband_theme");
  } catch {
    // No storage, as in a private window: the system decides.
  }

  if (choice !== "light" && choice !== "dark") {
    choice = window.matchMedia?.("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  }
  document.documentElement.classList.add(choice);
})();
