/**
 * For the static site: its header holds `<div id="sb-feedback">` and loads `/feedback/widget.js`. A
 * shadow root keeps the app's Tailwind and the site's CSS apart.
 */
import { SHARED_STRINGS } from "@shared/config";
import { cn } from "@shared/lib/utils";
import { buttonVariants } from "@shared/ui/button-variants";

import styles from "./feedback-widget.css?inline";

export const MOUNT_ID = "sb-feedback";

/**
 * A browser takes Tailwind's `@property` rules only from the document, not a shadow root; without
 * them borders vanish. The site does not use `--tw-…`.
 */
const registerProperties = (css: string) => {
  const rules = css.match(/@property\s+[\w-]+\s*\{[^}]*\}/g) ?? [];

  if (rules.length > 0) {
    const style = document.createElement("style");
    style.dataset.feedbackProperties = "";
    style.textContent = rules.join("\n");
    document.head.append(style);
  }
};

// Lucide's message-square, drawn here so that the button needs no React.
const ICON =
  '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 17a2 2 0 0 1-2 2H6.828a2 2 0 0 0-1.414.586l-2.202 2.202A.71.71 0 0 1 2 21.286V5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2z"/></svg>';

const loadPanel = () => import("./feedback-widget-panel");

/**
 * A plain button first: React and the panel, about 115 KB compressed, load when a visitor points
 * at it, focuses it or clicks it, rather than on every page of the site. The click then opens the
 * panel, which takes the button's place. The recorder of console errors starts with the panel: the
 * site's pages call no API, so a report from them loses only errors from before that.
 */
const mount = (host: HTMLElement) => {
  registerProperties(styles);
  const shadow = host.attachShadow({ mode: "open" });
  const style = document.createElement("style");
  style.textContent = styles;
  const root = document.createElement("div");
  // The panel's own layer, so that it draws over the page from inside the header.
  const layer = document.createElement("div");
  const button = document.createElement("button");
  button.type = "button";
  button.setAttribute("aria-haspopup", "dialog");
  button.className = cn(
    buttonVariants({ variant: "outline", size: "sm" }),
    "sb-header__feedback",
  );
  button.innerHTML = ICON;
  button.append(SHARED_STRINGS.feedbackButton);
  root.append(button);
  shadow.append(style, root, layer);

  const prefetch = () => {
    loadPanel().catch(() => undefined);
  };
  button.addEventListener("pointerenter", prefetch, { once: true });
  button.addEventListener("focus", prefetch, { once: true });
  // Busy rather than disabled, so that a keyboard user keeps focus on it while the panel loads.
  button.addEventListener("click", () => {
    if (button.getAttribute("aria-busy") === "true") {
      return;
    }
    button.setAttribute("aria-busy", "true");
    loadPanel()
      .then(({ mountPanel }) => {
        // React's first render takes the button's place; if it cannot start, the button stays.
        mountPanel(root, layer);
      })
      .catch(() => {
        // A failed load leaves the button, which tries again.
        button.removeAttribute("aria-busy");
      });
  });
};

/**
 * Console errors from before the panel loads, which the recorder takes when it starts, so a
 * report from the site still holds an error from the page's load. Kept only until then, and at
 * most a few.
 */
const EARLY = Symbol.for("seeband.feedbackEarly");
const RECORDING = Symbol.for("seeband.feedbackRecorder");
const MAX_EARLY = 20;

const keepEarlyErrors = (target: Window & typeof globalThis) => {
  const marked = target as unknown as Record<symbol, unknown>;
  const early: { level: string; values: unknown[] }[] = [];
  marked[EARLY] = early;
  const keep = (level: string, values: unknown[]) => {
    if (marked[RECORDING] !== true && early.length < MAX_EARLY) {
      early.push({ level, values });
    }
  };
  const write = target.console.error.bind(target.console);
  target.console.error = (...values: unknown[]) => {
    keep("error", values);
    write(...values);
  };
  target.addEventListener("error", (event) => {
    keep("uncaught", [event.error ?? event.message]);
  });
  target.addEventListener("unhandledrejection", (event) => {
    keep("rejection", [event.reason]);
  });
};

keepEarlyErrors(window);
const host = document.getElementById(MOUNT_ID);

if (host !== null && host.shadowRoot === null) {
  mount(host);
}
