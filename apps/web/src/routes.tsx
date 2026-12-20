import { Navigate, type RouteObject } from "react-router";

import { FitPage } from "@pages/fit-page";
import { NotFoundPage, PageErrorView, ShellErrorView } from "@pages/messages";
import { ResultsPage } from "@pages/results-page";
import { AppShell } from "@shell/app-shell";

export const ROUTES: RouteObject[] = [
  {
    element: <AppShell />,
    errorElement: <ShellErrorView />,
    children: [
      {
        errorElement: <PageErrorView />,
        children: [
          { index: true, element: <Navigate to="/fit" replace /> },
          { path: "fit", element: <FitPage /> },
          { path: "results", element: <ResultsPage /> },
          { path: "*", element: <NotFoundPage /> },
        ],
      },
    ],
  },
];
