import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";

// The app calls `/api` on its own origin, as the API's errors have no CORS headers. This chooses
// where that goes: the mock by default, or the API with `pnpm dev:api`.
const apiProxy = {
  "/api": process.env.SEEBAND_API_TARGET ?? "http://127.0.0.1:4010",
};

/**
 * The public site's paths, which Caddy serves beside the app on one origin. With
 * `SEEBAND_SITE_TARGET`, the dev server sends them to the built site there (`astro preview`), so
 * that links between the two work on one port. Not to `astro dev`: its modules use Vite's own
 * /@fs and /@id paths, which are this server's too. Without it, as in tests, they stay the app's.
 */
const siteTarget = process.env.SEEBAND_SITE_TARGET;
const siteProxy =
  siteTarget === undefined || siteTarget === ""
    ? {}
    : Object.fromEntries(
        [
          "^/$",
          "^/conventions(/|$)",
          "^/changelog(/|$)",
          "^/guide(/|$)",
          "^/examples(/|$)",
          "^/_astro/",
          "^/favicon\\.(svg|ico)$",
          "^/apple-touch-icon\\.png$",
          "^/robots\\.txt$",
          "^/sitemap\\.xml$",
        ].map((path) => [path, siteTarget]),
      );

// Exported files name the app's version.
const { version } = JSON.parse(
  readFileSync(new URL("./package.json", import.meta.url), "utf8"),
) as { version: string };

// The checkout the app is built in, whose commit it names, and git's short form of a commit.
const checkout = fileURLToPath(new URL("../..", import.meta.url));
const SHORT = 12;

/**
 * The commit the app is built from: `SEEBAND_COMMIT`, which an image build should set, or git's,
 * with -dirty for uncommitted changes, or null if neither knows, rather than a made-up value. Git
 * is asked only if this project's checkout is its top level, as an app built inside some other
 * repository would otherwise name that one's commit. Read when the config loads, so the dev
 * server's -dirty is that of its start.
 */
const commit = (): string | null => {
  const chosen = process.env.SEEBAND_COMMIT?.trim();

  if (chosen) {
    // A full hash in git's short form, as a commit found in git reads.
    return /^[0-9a-f]{13,40}$/.test(chosen) ? chosen.slice(0, SHORT) : chosen;
  }
  const git = (...args: string[]) =>
    execFileSync("git", args, {
      cwd: checkout,
      encoding: "utf8",
      timeout: 2000,
      // A build with no git, or no checkout, says nothing about it, as null is the answer.
      stdio: ["ignore", "pipe", "ignore"],
    }).trim();
  try {
    if (resolve(git("rev-parse", "--show-toplevel")) !== resolve(checkout)) {
      return null;
    }
    const head = git("rev-parse", `--short=${String(SHORT)}`, "HEAD");
    const changes = git("status", "--porcelain", "--untracked-files=no");

    return head === "" ? null : changes === "" ? head : `${head}-dirty`;
  } catch {
    return null;
  }
};

/**
 * Plotly's registry asks for maplibre's styles, which only its map traces need. A bundle would
 * otherwise ship them, 83 KB, with the scatter-only core, which draws no map.
 */
const MAP_STYLES = "maplibre-gl/dist/maplibre-gl.css";
const NO_MAP_STYLES = "\0seeband-no-map-styles";

const noMapStyles = (): Plugin => ({
  name: "seeband-no-map-styles",
  enforce: "pre",
  resolveId: (id) => (id === MAP_STYLES ? NO_MAP_STYLES : null),
  load: (id) => (id === NO_MAP_STYLES ? "export {};" : null),
});

/**
 * The feedback panel for the public site's pages, at a fixed address they can load:
 * `/feedback/widget.js`. A build writes it there. The dev server answers that address with a
 * module that sets up React's refresh, which a page Vite did not serve lacks, and then loads the
 * source.
 */
const WIDGET_PATH = "/feedback/widget.js";
const WIDGET_ENTRY = "src/app/entrypoint/feedback-widget.tsx";

const THEME_BOOT = fileURLToPath(
  new URL("../site/public/theme-boot.js", import.meta.url),
);

/**
 * The site's `/theme-boot.js`, which the app's page loads and Caddy serves from the site. The dev
 * server answers it from the site's file, so that tests, with no site, get it too.
 */
const themeBoot = (): Plugin => ({
  name: "seeband-theme-boot",
  configureServer: (server) => {
    server.middlewares.use((request, response, next) => {
      if (request.url?.split("?")[0] !== "/theme-boot.js") {
        next();

        return;
      }
      response.setHeader("Content-Type", "text/javascript");
      response.end(readFileSync(THEME_BOOT, "utf8"));
    });
  },
});

const feedbackWidget = (): Plugin => ({
  name: "seeband-feedback-widget",
  configureServer: (server) => {
    server.middlewares.use((request, response, next) => {
      if (request.url?.split("?")[0] !== WIDGET_PATH) {
        next();

        return;
      }
      response.setHeader("Content-Type", "text/javascript");
      response.end(
        [
          'import RefreshRuntime from "/@react-refresh";',
          "RefreshRuntime.injectIntoGlobalHook(window);",
          "window.$RefreshReg$ = () => {};",
          "window.$RefreshSig$ = () => (type) => type;",
          "window.__vite_plugin_react_preamble_installed__ = true;",
          `await import("/${WIDGET_ENTRY}");`,
        ].join("\n"),
      );
    });
  },
});

export default defineConfig({
  define: {
    __APP_VERSION__: JSON.stringify(version),
    __APP_COMMIT__: JSON.stringify(commit()),
    // Plotly's sources reach a browser's globals through Node's `global`, as in has-hover.
    global: "globalThis",
  },
  server: { proxy: { ...apiProxy, ...siteProxy } },
  preview: { proxy: apiProxy },
  plugins: [
    react(),
    tailwindcss(),
    feedbackWidget(),
    themeBoot(),
    noMapStyles(),
  ],
  build: {
    rollupOptions: {
      input: {
        main: fileURLToPath(new URL("./index.html", import.meta.url)),
        widget: fileURLToPath(new URL(WIDGET_ENTRY, import.meta.url)),
      },
      output: {
        entryFileNames: (chunk) =>
          chunk.name === "widget"
            ? WIDGET_PATH.slice(1)
            : "assets/[name]-[hash].js",
      },
    },
  },
  resolve: {
    // Each layer of src by name, so that npm scopes such as @tanstack stay packages.
    alias: [
      {
        find: /^@(app|pages|widgets|features|entities|shared)(?=\/|$)/,
        replacement: fileURLToPath(new URL("./src/$1", import.meta.url)),
      },
      {
        find: /^@e2e(?=\/)/,
        replacement: fileURLToPath(new URL("./e2e", import.meta.url)),
      },
    ],
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}", "tests/**/*.test.ts"],
  },
});
