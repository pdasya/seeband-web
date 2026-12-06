/**
 * The feedback button and panel for the public site's pages, which are static and have no React.
 *
 * The site's header holds `<div id="sb-feedback">` and loads this file as `/feedback/widget.js`.
 * It draws in a shadow root, with its own styles, so that the app's Tailwind and the site's CSS
 * stay apart.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { FeedbackPanel } from "@/feedback/FeedbackPanel";
import { feedbackRecorder } from "@/feedback/recorder";

import styles from "./widget.css?inline";

export const MOUNT_ID = "sb-feedback";

/**
 * Tailwind's `@property` rules, which a browser takes only from the document, not from a shadow
 * root. Without them, values such as a border's style have no initial value, and borders vanish.
 * They register custom properties named `--tw-…`, which the site does not use.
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
