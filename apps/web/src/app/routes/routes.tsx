import { lazy, Suspense, useState } from "react";
import { Navigate, Outlet, type RouteObject } from "react-router";

import { FitPage } from "@pages/fit";
import { NotFoundPage, PageErrorView, ShellErrorView } from "@pages/messages";
import type { ResultsPage as ResultsPageType } from "@pages/results";
import { AppShell } from "@widgets/app-shell";

interface ResultsModule {
  ResultsPage: typeof ResultsPageType;
}

// Out of the entry, as the first screen is the fit.
let loadedResults: ResultsModule | null = null;

const loadResults = () =>
  import("@pages/results").then((module) => {
    loadedResults = module;

    return module;
  });

const LazyResultsPage = lazy(() =>
  loadResults().then(({ ResultsPage: page }) => ({ default: page })),
);

/**
 * Once loaded, the page draws at once, as before it was split off: a move that waits keeps the
 * last page on screen, and a move back before it ends would keep that page's state, which leaving
 * it otherwise drops. The choice is made once per visit, so a page is never drawn twice.
 */
const ResultsRoute = () => {
  const [loaded] = useState(() => loadedResults);

  return loaded === null ? <LazyResultsPage /> : <loaded.ResultsPage />;
};

/** Loads the later pages beside the first, so that a move to one does not wait for it. */
export const preloadPages = () => {
  // A failure shows when the page is opened, which loads it again.
  loadResults().catch(() => undefined);
};

export const ROUTES: RouteObject[] = [
  {
    element: <AppShell />,
    errorElement: <ShellErrorView />,
    children: [
      {
        errorElement: <PageErrorView />,
        // Around every page, so that a move to one still loading keeps the last on screen.
        element: (
          <Suspense>
            <Outlet />
          </Suspense>
        ),
        children: [
          { index: true, element: <Navigate to="/fit" replace /> },
          { path: "fit", element: <FitPage /> },
          { path: "results", element: <ResultsRoute /> },
          { path: "*", element: <NotFoundPage /> },
        ],
      },
    ],
  },
];
