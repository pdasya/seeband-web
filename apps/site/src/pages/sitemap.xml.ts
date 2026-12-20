// Every page but 404, with a trailing slash as the build writes directories; absolute addresses
// need a site address, so a closed-host build lists none.
import type { APIRoute } from "astro";

const PAGES = Object.keys(import.meta.glob("./**/*.{astro,md,mdx}"));

/** A page's address from its file: ./guide.mdx and ./guide/index.mdx are both /guide/. */
const pathOf = (file: string): string => {
  const path = file
    .replace(/^\.\//, "")
    .replace(/\.(astro|md|mdx)$/, "")
    .replace(/(^|\/)index$/, "");

  return path === "" ? "/" : `/${path}/`;
};

export const GET: APIRoute = ({ site }) => {
  const urls = (site === undefined ? [] : PAGES)
    .filter((file) => !file.endsWith("/404.astro"))
    .map(pathOf)
    .sort()
    .map((path) => `  <url><loc>${new URL(path, site).href}</loc></url>`);
  const xml = [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ...urls,
    "</urlset>",
  ].join("\n");

  return new Response(`${xml}\n`, {
    headers: { "Content-Type": "application/xml; charset=utf-8" },
  });
};
