import { Navigate, type RouteObject } from "react-router";

import { FitPage } from "@pages/fit";
import { NotFoundPage, PageErrorView, ShellErrorView } from "@pages/messages";
import type { ResultsPage } from "@pages/results";
import { AppShell } from "@widgets/app-shell";

interface ResultsModule {
  ResultsPage: typeof ResultsPage;
}

let results: Promise<ResultsModule> | null = null;

// Out of the entry, as the first screen is the fit. A failed load is dropped, so that the next
// visit asks again: after a release replaces the chunks, a kept failure would last until a reload.
const loadResults = (): Promise<ResultsModule> => {
  results ??= import("@pages/results").catch((error: unknown) => {
    results = null;
    throw error;
  });

  return results;
};

/** Loads the later pages beside the first, so that a move to one does not wait for it. */
export const preloadPages = () => {
  // A failure shows when the page is opened, which loads it again.
  loadResults().catch(() => undefined);
};

// A hard load of a page still loading shows the shell around it, empty until it is in.
const EmptyPage = () => null;

export const ROUTES: RouteObject[] = [
  {
    element: <AppShell />,
    errorElement: <ShellErrorView />,
    children: [
      {
        errorElement: <PageErrorView />,
        HydrateFallback: EmptyPage,
        children: [
          { index: true, element: <Navigate to="/fit" replace /> },
          { path: "fit", element: <FitPage /> },
          {
            path: "results",
            // The router moves once the page is in, so the last stays mounted until then, and a
            // move back meanwhile keeps what was typed there.
            lazy: async () => {
              const { ResultsPage: Component } = await loadResults();

              return { Component };
            },
          },
          { path: "*", element: <NotFoundPage /> },
        ],
      },
    ],
  },
];
