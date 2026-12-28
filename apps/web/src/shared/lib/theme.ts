import {
  readThemeChoice,
  subscribeThemeChoice,
  type ThemeChoice,
} from "@seeband/ui/theme";
import { useSyncExternalStore } from "react";

const subscribeChoice = (onChange: () => void) =>
  subscribeThemeChoice(window, onChange);

/** The theme the user chose, or the system's, as the header's switch shows it. */
export const useThemeChoice = (): ThemeChoice =>
  useSyncExternalStore(
    subscribeChoice,
    () => readThemeChoice(window),
    () => "system",
  );

const subscribeDark = (onChange: () => void) => {
  const observer = new MutationObserver(onChange);
  observer.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["class"],
  });

  return () => {
    observer.disconnect();
  };
};

/**
 * Whether the page is dark now: the class on <html>, which follows the choice, the system and
 * printing. For what reads the colours itself, such as a chart.
 */
export const useDarkTheme = (): boolean =>
  useSyncExternalStore(
    subscribeDark,
    () => document.documentElement.classList.contains("dark"),
    () => false,
  );
