import { followTheme } from "@seeband/ui/theme";
import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router";

import { feedbackRecorder } from "@features/send-feedback";
import {
  compositionModelsQuery,
  createQueryClient,
  modelsQuery,
} from "@shared/api";
import { loadPlotly } from "@shared/ui/transport-chart";

import { preloadPages, ROUTES } from "../routes/routes";

import "../styles/index.css";

// First, so that a feedback report can hold the earliest calls and errors.
feedbackRecorder.install(window);
// `/theme-boot.js` has set the theme before the first paint where it is served; this keeps it in
// step with the system, other tabs and printing.
followTheme(window);

const root = document.getElementById("root");

if (root === null) {
  throw new Error("The page has no root element");
}
const queryClient = createQueryClient();
// What the fit screen draws first starts now, beside the first render rather than after it: both
// model lists, and Plotly, which only that screen needs at once.
void queryClient.prefetchQuery(modelsQuery);
void queryClient.prefetchQuery(compositionModelsQuery);

if (/^\/(fit(\/|$)|$)/.test(window.location.pathname)) {
  // A chart that cannot load says so itself, and tries again.
  loadPlotly().catch(() => undefined);
}
const router = createBrowserRouter(ROUTES);
createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
preloadPages();
