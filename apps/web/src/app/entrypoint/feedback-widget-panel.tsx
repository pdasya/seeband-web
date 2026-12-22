/** The feedback panel itself, with React, loaded on the site only once a visitor asks for it. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { FeedbackPanel, feedbackRecorder } from "@features/send-feedback";

export const mountPanel = (root: HTMLElement, layer: HTMLElement): void => {
  feedbackRecorder.install(window);
  const page = window.location.pathname;
  createRoot(root).render(
    <StrictMode>
      <QueryClientProvider client={new QueryClient()}>
        <FeedbackPanel
          page={page}
          state={() => ({ page, app_version: __APP_VERSION__, site: true })}
          container={layer}
          openAtStart
        />
      </QueryClientProvider>
    </StrictMode>,
  );
};
