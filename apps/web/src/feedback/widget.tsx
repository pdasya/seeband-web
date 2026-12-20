/**
 * For the static site: its header holds `<div id="sb-feedback">` and loads `/feedback/widget.js`. A
 * shadow root keeps the app's Tailwind and the site's CSS apart.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { FeedbackPanel } from "@feedback/feedback-panel";
import { feedbackRecorder } from "@feedback/recorder";

import styles from "./widget.css?inline";

export const MOUNT_ID = "sb-feedback";

/**
 * A browser takes Tailwind's `@property` rules only from the document, not a shadow root; without
 * them borders vanish. The site does not use `--tw-…`.
 */
function registerProperties(css: string) {
  const rules = css.match(/@property\s+[\w-]+\s*\{[^}]*\}/g) ?? [];

  if (rules.length > 0) {
    const style = document.createElement("style");
    style.dataset.feedbackProperties = "";
    style.textContent = rules.join("\n");
    document.head.append(style);
  }
}

function mount(host: HTMLElement) {
  registerProperties(styles);
  const shadow = host.attachShadow({ mode: "open" });
  const style = document.createElement("style");
  style.textContent = styles;
  const root = document.createElement("div");
  // The panel's own layer, so that it draws over the page from inside the header.
  const layer = document.createElement("div");
  shadow.append(style, root, layer);
  const page = window.location.pathname;
  createRoot(root).render(
    <StrictMode>
      <QueryClientProvider client={new QueryClient()}>
        <FeedbackPanel
          page={page}
          state={() => ({ page, app_version: __APP_VERSION__, site: true })}
          container={layer}
        />
      </QueryClientProvider>
    </StrictMode>,
  );
}

feedbackRecorder.install(window);
const host = document.getElementById(MOUNT_ID);

if (host !== null && host.shadowRoot === null) {
  mount(host);
}
