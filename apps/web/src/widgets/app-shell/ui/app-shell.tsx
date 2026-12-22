import { useEffect, useRef } from "react";
import { Outlet, useLocation, useNavigationType } from "react-router";

import { useInterpolation } from "@features/interpolate";

import { APP_SHELL_STRINGS } from "../config/strings";
import { useLeaveWarning } from "../model/use-leave-warning";
import { useTabSession } from "../model/use-tab-session";
import { AppHeader } from "./app-header";

const MAIN_ID = "main";

export const AppShell = () => {
  const { pathname, hash } = useLocation();
  const navigation = useNavigationType();
  useInterpolation();
  useLeaveWarning(useTabSession());
  const main = useRef<HTMLElement>(null);
  const shownPath = useRef(pathname);

  // After an in-app move, focus and scroll go to the new screen's top so a screen reader speaks;
  // back, forward and anchors keep the browser's place.
  useEffect(() => {
    if (shownPath.current !== pathname) {
      shownPath.current = pathname;
      main.current?.focus({ preventScroll: true });

      if (navigation !== "POP" && hash === "") {
        window.scrollTo(0, 0);
      }
    }
  }, [pathname, navigation, hash]);

  return (
    <div className="min-h-screen">
      <a
        href={`#${MAIN_ID}`}
        className="sr-only rounded-md bg-background px-3 py-1.5 font-medium focus:not-sr-only focus:absolute focus:top-3 focus:left-3 focus:z-10"
      >
        {APP_SHELL_STRINGS.skipToContent}
      </a>
      <AppHeader />
      <main
        ref={main}
        id={MAIN_ID}
        tabIndex={-1}
        className="mx-auto box-border max-w-[var(--layout-max-width)] p-6 outline-none"
      >
        <Outlet />
      </main>
    </div>
  );
};
