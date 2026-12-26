import type { ThemeChoice } from "../theme/theme";

/** What the header shows. Both wrappers take this, so that they cannot offer different things. */
export interface HeaderLink {
  id: string;
  label: string;
  href: string;
  current?: boolean;
}

export interface HeaderLanguage {
  code: string;
  /** Short, as on the button, such as `EN`. */
  label: string;
  /** Full, for a screen reader, such as `English`. */
  name: string;
}

export interface HeaderLanguages {
  /** The label of the group, for a screen reader. */
  label: string;
  options: readonly HeaderLanguage[];
  current: string;
}

export interface HeaderThemeOption {
  code: ThemeChoice;
  /** Shown beside its icon in the menu, such as `Dark`. */
  name: string;
}

export interface HeaderThemes {
  /** The label of the group, for a screen reader. */
  label: string;
  options: readonly HeaderThemeOption[];
  /** Unknown to a static page, whose script marks it once the page has loaded. */
  current?: ThemeChoice;
}

export interface HeaderModel {
  name: string;
  /**
   * The name of the link that the logo and the name make, for a screen reader. It starts with
   * `name`, so that a voice command naming what is on screen finds it, such as
   * `SeeBand, overview`.
   */
  homeLabel: string;
  /** Where the logo and the name lead: the overview. */
  homeHref?: string;
  stage: string;
  navigationLabel: string;
  links: readonly HeaderLink[];
  /** Left out until there is more than one language to choose. */
  languages?: HeaderLanguages;
  themes?: HeaderThemes;
}

export const HOME_HREF = "/";

export const LOGO_PATHS = [
  "M3 20c3-10 6-14 9-14s6 4 9 14",
  "M3 4c3 6 6 8 9 8s6-2 9-8",
] as const;

/** Lucide's monitor, sun and moon (ISC licence), drawn with the logo's stroke. */
export const THEME_ICON_PATHS: Record<ThemeChoice, readonly string[]> = {
  system: [
    "M4 3h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z",
    "M8 21h8",
    "M12 17v4",
  ],
  light: [
    "M12 8a4 4 0 1 0 0 8a4 4 0 1 0 0-8z",
    "M12 2v2",
    "M12 20v2",
    "m4.93 4.93 1.41 1.41",
    "m17.66 17.66 1.41 1.41",
    "M2 12h2",
    "M20 12h2",
    "m6.34 17.66-1.41 1.41",
    "m19.07 4.93-1.41 1.41",
  ],
  dark: ["M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9z"],
};

/** Lucide's check, beside the current choice, so that it is not told by colour alone. */
export const CHECK_PATH = "M20 6 9 17l-5-5";

/** The theme button's name, with the current choice, such as `Theme: Dark`. */
export const themeTriggerLabel = (themes: HeaderThemes): string => {
  const current = themes.current ?? "system";
  const option = themes.options.find(({ code }) => code === current);

  return option === undefined
    ? themes.label
    : `${themes.label}: ${option.name}`;
};

export const linkClass = (current: boolean | undefined): string =>
  current === true
    ? "sb-header__link sb-header__link--current"
    : "sb-header__link";

export const hasLanguageChoice = (
  languages: HeaderLanguages | undefined,
): languages is HeaderLanguages =>
  languages !== undefined && languages.options.length > 1;
