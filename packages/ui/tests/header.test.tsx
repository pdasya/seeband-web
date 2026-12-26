import { experimental_AstroContainer as AstroContainer } from "astro/container";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, test } from "vitest";

import {
  LANGUAGE_COOKIE,
  languageCookie,
  readLanguage,
} from "../src/header/language";
import type { HeaderModel } from "../src/header/model";
import { SiteHeader } from "../src/header/site-header";
import AstroHeader from "../src/header/site-header.astro";

const MODEL: HeaderModel = {
  name: "SeeBand",
  homeLabel: "SeeBand, overview",
  stage: "web · prototype",
  navigationLabel: "Sections",
  links: [
    { id: "overview", label: "Overview", href: "/" },
    { id: "fit", label: "Model fit", href: "/app/fit", current: true },
  ],
};
const WITH_LANGUAGES: HeaderModel = {
  ...MODEL,
  languages: {
    label: "Language",
    current: "de",
    options: [
      { code: "en", label: "EN", name: "English" },
      { code: "de", label: "DE", name: "Deutsch" },
    ],
  },
};

/** Compares what a browser would build, as the two write the same markup differently. */
const normalise = (html: string): string => {
  const withoutAstro = html
    .replace(/<script[\s\S]*?<\/script>/g, "")
    .replace(/\sdata-astro-[\w-]*(="[^"]*")?/g, "")
    .replace(/<!--[\s\S]*?-->/g, "");

  return withoutAstro
    .replace(/>\s+</g, "><")
    .replace(
      /<(\w+)((?:\s+[\w:-]+(?:="[^"]*")?)+)(\s*\/?)>/g,
      (_, tag, attrs, end) => {
        const sorted = (attrs.match(/[\w:-]+(?:="[^"]*")?/g) ?? [])
          .sort()
          .join(" ");

        return `<${tag} ${sorted}${end.trim()}>`;
      },
    )
    .replace(/<path ([^>]*?)\s*\/?>(<\/path>)?/g, "<path $1/>")
    .trim();
};

const renderAstro = async (model: HeaderModel): Promise<string> => {
  const container = await AstroContainer.create();

  return container.renderToString(AstroHeader as never, {
    props: model as never,
  });
};

const WITH_THEMES: HeaderModel = {
  ...MODEL,
  themes: {
    label: "Theme",
    options: [
      { code: "system", name: "As the system" },
      { code: "light", name: "Light" },
      { code: "dark", name: "Dark" },
    ],
  },
};

describe("both wrappers", () => {
  test.each([
    ["no language choice", MODEL],
    ["a language choice", WITH_LANGUAGES],
    ["a theme choice", WITH_THEMES],
  ])("draw the same markup with %s", async (_, model) => {
    const astro = normalise(await renderAstro(model));
    const react = normalise(renderToStaticMarkup(<SiteHeader {...model} />));

    expect(astro).toBe(react);
    expect(react).toContain("sb-header__link--current");
    expect(react).toContain('aria-current="page"');
  });
});

/** The brand link: its attributes, in any order, and what it holds. */
const homeLink = (html: string) => {
  const match =
    /<a\b([^>]*\bclass="sb-header__home"[^>]*)>([\s\S]*?)<\/a>/.exec(html);

  if (match === null) {
    return null;
  }
  const attributes = Object.fromEntries(
    [...(match[1] ?? "").matchAll(/([\w-]+)="([^"]*)"/g)].map((m) => [
      m[1],
      m[2],
    ]),
  );

  return { attributes, content: match[2] ?? "" };
};

describe("the logo and the name", () => {
  test("are one link to the overview, with the stage outside it", async () => {
    for (const html of [
      renderToStaticMarkup(<SiteHeader {...MODEL} />),
      await renderAstro(MODEL),
    ]) {
      const link = homeLink(html);

      expect(link?.attributes).toMatchObject({
        href: "/",
        "aria-label": "SeeBand, overview",
      });
      expect(link?.content).toContain("sb-header__logo");
      expect(link?.content).toMatch(
        /<span class="sb-header__name"[^>]*>SeeBand<\/span>/,
      );
      expect(link?.content).not.toContain("sb-header__stage");
      expect(html).toMatch(
        /<span class="sb-header__stage"[^>]*>web · prototype<\/span>/,
      );
    }
  });

  test("lead where the model says", async () => {
    const model = { ...MODEL, homeHref: "/en/" };

    expect(
      homeLink(renderToStaticMarkup(<SiteHeader {...model} />))?.attributes
        .href,
    ).toBe("/en/");
    expect(homeLink(await renderAstro(model))?.attributes.href).toBe("/en/");
  });
});

describe("the language switch", () => {
  test.each([
    ["none", undefined],
    [
      "one language",
      {
        label: "Language",
        current: "en",
        options: [{ code: "en", label: "EN", name: "English" }],
      },
    ],
  ])("is left out with %s", (_, languages) => {
    const html = renderToStaticMarkup(
      <SiteHeader {...MODEL} {...(languages ? { languages } : {})} />,
    );

    expect(html).not.toContain("sb-header__languages");
  });

  test("marks the current language", () => {
    const html = renderToStaticMarkup(<SiteHeader {...WITH_LANGUAGES} />);

    expect(html).toContain('role="group" aria-label="Language"');
    expect(html).toContain('aria-pressed="true" aria-label="Deutsch"');
    expect(html).toContain('aria-pressed="false" aria-label="English"');
    expect(html).not.toContain('role="radio');
  });
});

describe("the language cookie", () => {
  const LANGUAGES = ["en", "de"] as const;

  test.each([
    ["", "en"],
    [`${LANGUAGE_COOKIE}=de`, "de"],
    [`other=1; ${LANGUAGE_COOKIE}=de; more=2`, "de"],
    [`${LANGUAGE_COOKIE}=fr`, "en"],
    [`not_${LANGUAGE_COOKIE}=de`, "en"],
  ])("from %j reads %s", (cookies, expected) => {
    expect(readLanguage(cookies, LANGUAGES, "en")).toBe(expected);
  });

  test.each(["de", "pt-BR", "a/b", "a=b", "ü"])(
    "reads back what it wrote for %s",
    (language) => {
      const [pair] = languageCookie(language).split(";");

      expect(readLanguage(pair ?? "", [language, "en"], "en")).toBe(language);
    },
  );

  test("a value that cannot be decoded gives the fallback", () => {
    expect(
      readLanguage(`${LANGUAGE_COOKIE}=%E0%A4%A`, ["de", "en"], "en"),
    ).toBe("en");
  });

  test("covers the site and the app, and lasts", () => {
    const cookie = languageCookie("de");

    expect(cookie).toContain(`${LANGUAGE_COOKIE}=de`);
    expect(cookie).toContain("Path=/");
    expect(cookie).toContain("SameSite=Lax");
    expect(cookie).toContain("Max-Age=31536000");
  });
});
