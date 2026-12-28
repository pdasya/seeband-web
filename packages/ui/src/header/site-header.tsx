import { Fragment, type ReactNode, useEffect, useRef } from "react";

import type { ThemeChoice } from "../theme/theme";
import {
  CHECK_PATH,
  hasLanguageChoice,
  type HeaderLink,
  type HeaderModel,
  type HeaderThemes,
  HOME_HREF,
  linkClass,
  LOGO_PATHS,
  THEME_ICON_PATHS,
  themeTriggerLabel,
} from "./model";
import { bindThemeMenu } from "./theme-menu";

export interface SiteHeaderProps extends HeaderModel {
  /** Draws a link, for a router. By default, a plain link. */
  renderLink?: (link: HeaderLink) => ReactNode;
  onLanguageChange?: (code: string) => void;
  onThemeChange?: (choice: ThemeChoice) => void;
  /** Controls at the right end, after the links, such as the app's feedback button. */
  actions?: ReactNode;
}

const PlainLink = (link: HeaderLink) => (
  <a
    href={link.href}
    className={linkClass(link.current)}
    {...(link.current === true ? { "aria-current": "page" as const } : {})}
  >
    {link.label}
  </a>
);

const ThemeIcon = ({ code }: { code: ThemeChoice }) => (
  <svg
    data-icon={code}
    width="16"
    height="16"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    {THEME_ICON_PATHS[code].map((path) => (
      <path key={path} d={path} />
    ))}
  </svg>
);

const ThemeSwitch = ({
  themes,
  onThemeChange,
}: {
  themes: HeaderThemes;
  onThemeChange: ((choice: ThemeChoice) => void) | undefined;
}) => {
  const menu = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (menu.current === null) {
      return;
    }

    return bindThemeMenu(menu.current);
  }, []);

  return (
    <div
      ref={menu}
      className="sb-header__theme-switch"
      data-theme-current={themes.current ?? "system"}
    >
      <button
        type="button"
        aria-label={themeTriggerLabel(themes)}
        aria-expanded="false"
        className="sb-header__theme-trigger"
      >
        {themes.options.map((option) => (
          <ThemeIcon key={option.code} code={option.code} />
        ))}
      </button>
      <div className="sb-header__theme-menu">
        <div
          role="group"
          aria-label={themes.label}
          className="sb-header__themes"
        >
          {themes.options.map((option) => (
            <button
              key={option.code}
              type="button"
              aria-pressed={option.code === themes.current}
              data-theme-choice={option.code}
              className="sb-header__theme"
              onClick={() => onThemeChange?.(option.code)}
            >
              <ThemeIcon code={option.code} />
              <span>{option.name}</span>
              <svg
                className="sb-header__theme-check"
                width="14"
                height="14"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d={CHECK_PATH} />
              </svg>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
};

/** The header for React. `site-header.astro` draws the same markup, and a test compares them. */
export const SiteHeader = ({
  name,
  homeLabel,
  homeHref = HOME_HREF,
  stage,
  navigationLabel,
  links,
  languages,
  themes,
  renderLink = PlainLink,
  onLanguageChange,
  onThemeChange,
  actions,
}: SiteHeaderProps) => (
  <header className="sb-header">
    <div className="sb-header__inner">
      <div className="sb-header__brand">
        <a href={homeHref} className="sb-header__home" aria-label={homeLabel}>
          <span className="sb-header__logo">
            <svg
              width="18"
              height="18"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              {LOGO_PATHS.map((path) => (
                <path key={path} d={path} />
              ))}
            </svg>
          </span>
          <span className="sb-header__name">{name}</span>
        </a>
        <span className="sb-header__stage">{stage}</span>
      </div>
      <nav aria-label={navigationLabel} className="sb-header__nav">
        {links.map((link) => (
          <Fragment key={link.id}>{renderLink(link)}</Fragment>
        ))}
      </nav>
      {(themes !== undefined || actions !== undefined) && (
        <div className="sb-header__actions">
          {themes !== undefined && (
            <ThemeSwitch themes={themes} onThemeChange={onThemeChange} />
          )}
          {actions}
        </div>
      )}
      {hasLanguageChoice(languages) && (
        <div
          role="group"
          aria-label={languages.label}
          className="sb-header__languages"
        >
          {languages.options.map((option) => (
            <button
              key={option.code}
              type="button"
              aria-pressed={option.code === languages.current}
              aria-label={option.name}
              data-language={option.code}
              className="sb-header__language"
              onClick={() => onLanguageChange?.(option.code)}
            >
              {option.label}
            </button>
          ))}
        </div>
      )}
    </div>
  </header>
);
