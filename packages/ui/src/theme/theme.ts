/**
 * The colour theme, shared by the site and the app through the browser's storage, as they are
 * separate builds on one origin. Before the first paint, `theme-boot.js` (the site's public files)
 * sets the same class from the same key, so a page never shows the other theme first.
 */
export const THEME_KEY = "seeband_theme";

export const THEME_CHOICES = ["system", "light", "dark"] as const;

export type ThemeChoice = (typeof THEME_CHOICES)[number];
export type Theme = "light" | "dark";

/** Sent on the window when this tab changes the choice; other tabs get a `storage` event. */
export const THEME_EVENT = "seeband-theme";

const DARK_QUERY = "(prefers-color-scheme: dark)";

// Storage can be absent or throw, as in a private window or with site data blocked; the theme then
// follows the system.
const storageOf = (win: Window): Storage | null => {
  try {
    return win.localStorage;
  } catch {
    return null;
  }
};

export const readThemeChoice = (win: Window): ThemeChoice => {
  try {
    const stored = storageOf(win)?.getItem(THEME_KEY);

    return stored === "light" || stored === "dark" ? stored : "system";
  } catch {
    return "system";
  }
};

export const resolveTheme = (
  choice: ThemeChoice,
  systemDark: boolean,
): Theme => (choice === "system" ? (systemDark ? "dark" : "light") : choice);

const systemIsDark = (win: Window): boolean =>
  win.matchMedia?.(DARK_QUERY).matches ?? false;

export const applyTheme = (root: HTMLElement, theme: Theme): void => {
  root.classList.toggle("dark", theme === "dark");
  root.classList.toggle("light", theme === "light");
};

const applyChoice = (win: Window): void => {
  applyTheme(
    win.document.documentElement,
    resolveTheme(readThemeChoice(win), systemIsDark(win)),
  );
};

export const setThemeChoice = (win: Window, choice: ThemeChoice): void => {
  try {
    if (choice === "system") {
      storageOf(win)?.removeItem(THEME_KEY);
    } else {
      storageOf(win)?.setItem(THEME_KEY, choice);
    }
  } catch {
    // Not kept, but still shown until the page is left.
  }
  applyTheme(
    win.document.documentElement,
    resolveTheme(choice, systemIsDark(win)),
  );
  win.dispatchEvent(new CustomEvent(THEME_EVENT));
};

/** Calls `onChange` when this tab or another one changes the choice. */
export const subscribeThemeChoice = (
  win: Window,
  onChange: () => void,
): (() => void) => {
  const onStorage = (event: StorageEvent) => {
    if (event.key === THEME_KEY || event.key === null) {
      onChange();
    }
  };
  win.addEventListener(THEME_EVENT, onChange);
  win.addEventListener("storage", onStorage);

  return () => {
    win.removeEventListener(THEME_EVENT, onChange);
    win.removeEventListener("storage", onStorage);
  };
};

/**
 * Applies the stored choice and keeps it applied: when the system's setting changes, when another
 * tab changes the choice, and while printing, which is always light, as a report goes on paper.
 */
export const followTheme = (win: Window): (() => void) => {
  const media = win.matchMedia?.(DARK_QUERY);
  const apply = () => {
    applyChoice(win);
  };
  const toPaper = () => {
    applyTheme(win.document.documentElement, "light");
  };
  apply();
  media?.addEventListener("change", apply);
  const unsubscribe = subscribeThemeChoice(win, apply);
  win.addEventListener("beforeprint", toPaper);
  win.addEventListener("afterprint", apply);

  return () => {
    media?.removeEventListener("change", apply);
    unsubscribe();
    win.removeEventListener("beforeprint", toPaper);
    win.removeEventListener("afterprint", apply);
  };
};
