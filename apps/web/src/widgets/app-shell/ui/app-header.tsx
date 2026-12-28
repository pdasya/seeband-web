import { linkClass } from "@seeband/ui/header-model";
import { SiteHeader } from "@seeband/ui/site-header";
import { setThemeChoice, THEME_CHOICES } from "@seeband/ui/theme";
import { NavLink, useLocation } from "react-router";

import { useSessionStore } from "@entities/session";
import { appState, FeedbackPanel } from "@features/send-feedback";
import { SHARED_STRINGS } from "@shared/config";
import { useThemeChoice } from "@shared/lib/theme";

import { APP_SHELL_STRINGS } from "../config/strings";

// Overview, Conventions and the guide belong to the public site, so they leave the app's router.
const SITE_LINKS = new Set(["overview", "conventions", "guide"]);

export const AppHeader = () => {
  const { navigation, theme } = APP_SHELL_STRINGS;
  const page = useLocation().pathname;
  const themeChoice = useThemeChoice();

  return (
    <SiteHeader
      name={SHARED_STRINGS.appName}
      homeLabel={APP_SHELL_STRINGS.appHomeLabel}
      stage={APP_SHELL_STRINGS.appStage}
      navigationLabel={navigation.label}
      themes={{
        label: theme.label,
        options: THEME_CHOICES.map((code) => ({ code, name: theme[code] })),
        current: themeChoice,
      }}
      onThemeChange={(choice) => {
        setThemeChoice(window, choice);
      }}
      actions={
        <FeedbackPanel
          page={page}
          state={() =>
            appState(useSessionStore.getState(), page, __APP_VERSION__)
          }
        />
      }
      links={[
        { id: "overview", label: navigation.overview, href: "/" },
        { id: "fit", label: navigation.fit, href: "/fit" },
        { id: "results", label: navigation.results, href: "/results" },
        {
          id: "conventions",
          label: navigation.conventions,
          href: "/conventions/",
        },
        { id: "guide", label: navigation.guide, href: "/guide/" },
      ]}
      renderLink={(link) =>
        SITE_LINKS.has(link.id) ? (
          <a href={link.href} className={linkClass(false)}>
            {link.label}
          </a>
        ) : (
          <NavLink
            to={link.href}
            className={({ isActive }) => linkClass(isActive)}
          >
            {link.label}
          </NavLink>
        )
      }
    />
  );
};
