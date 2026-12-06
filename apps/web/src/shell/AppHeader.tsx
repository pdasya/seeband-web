import { SiteHeader } from "@seeband/ui/SiteHeader";
import { linkClass } from "@seeband/ui/header-model";
import { NavLink, useLocation } from "react-router";

import { FeedbackPanel } from "@/feedback/FeedbackPanel";
import { appState } from "@/feedback/appState";
import { useSessionStore } from "@/session/store";
import { STRINGS } from "@/strings";

// Overview, Conventions and the guide belong to the public site, so they leave the app's router.
const SITE_LINKS = new Set(["overview", "conventions", "guide"]);

/** The shared header, with the app's links going through its router. */
export function AppHeader() {
  const { navigation } = STRINGS;
  const page = useLocation().pathname;
  return (
    <SiteHeader
      name={STRINGS.appName}
      homeLabel={STRINGS.appHomeLabel}
      stage={STRINGS.appStage}
      navigationLabel={navigation.label}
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
}
