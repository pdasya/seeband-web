import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router";

import { feedbackRecorder } from "@features/send-feedback";
import { ROUTES } from "@routes";
import { createQueryClient } from "@shared/api";

import "@index.css";

// First, so that a feedback report can hold the earliest calls and errors.
feedbackRecorder.install(window);

const root = document.getElementById("root");

if (root === null) {
  throw new Error("The page has no root element");
}
const router = createBrowserRouter(ROUTES);
createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
