import { readFileSync } from "node:fs";

import { describe, expect, test } from "vitest";

import {
  followTheme,
  readThemeChoice,
  resolveTheme,
  setThemeChoice,
  subscribeThemeChoice,
  THEME_KEY,
  type ThemeChoice,
} from "../src/theme/theme";

const BOOT = readFileSync(
  new URL("../../../apps/site/public/theme-boot.js", import.meta.url),
  "utf8",
);

interface FakeWindow extends EventTarget {
  localStorage: Storage;
  matchMedia: (query: string) => MediaQueryList;
  document: { documentElement: HTMLElement };
  setSystemDark: (dark: boolean) => void;
  classes: () => string[];
}

const fakeStorage = (initial: Record<string, string>, broken: boolean) => {
  const values = new Map(Object.entries(initial));
  const guard = () => {
    if (broken) {
      throw new Error("SecurityError");
    }
  };

  return {
    getItem: (key: string) => {
      guard();

      return values.get(key) ?? null;
    },
    setItem: (key: string, value: string) => {
      guard();
      values.set(key, value);
    },
    removeItem: (key: string) => {
      guard();
      values.delete(key);
    },
  } as unknown as Storage;
};

const fakeWindow = ({
  stored = {},
  systemDark = false,
  brokenStorage = false,
}: {
  stored?: Record<string, string>;
  systemDark?: boolean;
  brokenStorage?: boolean;
} = {}): FakeWindow => {
  const win = new EventTarget() as FakeWindow;
  const media = new EventTarget() as MediaQueryList & EventTarget;
  let dark = systemDark;
  Object.defineProperty(media, "matches", { get: () => dark });
  const classes = new Set<string>();
  win.localStorage = fakeStorage(stored, brokenStorage);
  win.matchMedia = () => media;
  win.document = {
    documentElement: {
      classList: {
        add: (name: string) => classes.add(name),
        toggle: (name: string, on: boolean) => {
          if (on) {
            classes.add(name);
          } else {
            classes.delete(name);
          }
        },
      },
    } as unknown as HTMLElement,
  };
  win.setSystemDark = (value) => {
    dark = value;
    media.dispatchEvent(new Event("change"));
  };
  win.classes = () => [...classes].sort();

  return win;
};

const boot = (win: FakeWindow) => {
  new Function("window", "document", BOOT)(win, win.document);
};

describe("the choice", () => {
  test.each([
    [{}, "system"],
    [{ [THEME_KEY]: "dark" }, "dark"],
    [{ [THEME_KEY]: "light" }, "light"],
    [{ [THEME_KEY]: "purple" }, "system"],
  ])("stored as %o reads as %s", (stored, choice) => {
    expect(readThemeChoice(fakeWindow({ stored }) as never)).toBe(choice);
  });

  test("without storage follows the system, and choosing still shows the theme", () => {
    const win = fakeWindow({ brokenStorage: true, systemDark: true });

    expect(readThemeChoice(win as never)).toBe("system");
    setThemeChoice(win as never, "light");
    expect(win.classes()).toEqual(["light"]);
  });

  test.each([
    ["system", false, "light"],
    ["system", true, "dark"],
    ["light", true, "light"],
    ["dark", false, "dark"],
  ] as const)("%s with a dark system %s is %s", (choice, dark, theme) => {
    expect(resolveTheme(choice, dark)).toBe(theme);
  });
});

describe("following", () => {
  test("the system's change, while the choice is the system", () => {
    const win = fakeWindow();
    followTheme(win as never);
    expect(win.classes()).toEqual(["light"]);

    win.setSystemDark(true);
    expect(win.classes()).toEqual(["dark"]);
  });

  test("not the system's change, once a theme is chosen", () => {
    const win = fakeWindow({ stored: { [THEME_KEY]: "light" } });
    followTheme(win as never);

    win.setSystemDark(true);
    expect(win.classes()).toEqual(["light"]);
  });

  test("a choice, and back to the system, which forgets it", () => {
    const win = fakeWindow({ systemDark: true });
    followTheme(win as never);
    let heard = 0;
    subscribeThemeChoice(win as never, () => {
      heard += 1;
    });

    setThemeChoice(win as never, "light");
    expect(win.classes()).toEqual(["light"]);
    expect(win.localStorage.getItem(THEME_KEY)).toBe("light");

    setThemeChoice(win as never, "system");
    expect(win.classes()).toEqual(["dark"]);
    expect(win.localStorage.getItem(THEME_KEY)).toBeNull();
    expect(heard).toBe(2);
  });

  test("another tab's choice", () => {
    const win = fakeWindow();
    followTheme(win as never);
    win.localStorage.setItem(THEME_KEY, "dark");

    win.dispatchEvent(Object.assign(new Event("storage"), { key: THEME_KEY }));
    expect(win.classes()).toEqual(["dark"]);
  });

  test("print, which is light, and the theme again after it", () => {
    const win = fakeWindow({ stored: { [THEME_KEY]: "dark" } });
    followTheme(win as never);

    win.dispatchEvent(new Event("beforeprint"));
    expect(win.classes()).toEqual(["light"]);
    win.dispatchEvent(new Event("afterprint"));
    expect(win.classes()).toEqual(["dark"]);
  });

  test("stops when asked", () => {
    const win = fakeWindow();
    const stop = followTheme(win as never);
    stop();

    win.setSystemDark(true);
    expect(win.classes()).toEqual(["light"]);
  });
});

describe("the script before the first paint", () => {
  test.each([
    [undefined, false],
    [undefined, true],
    ["light", true],
    ["dark", false],
    ["purple", true],
  ] as const)(
    "sets what the module would, for a choice of %s and a dark system %s",
    (stored, systemDark) => {
      const win = fakeWindow({
        stored: stored === undefined ? {} : { [THEME_KEY]: stored },
        systemDark,
      });
      boot(win);

      expect(win.classes()).toEqual([
        resolveTheme(readThemeChoice(win as never), systemDark),
      ]);
    },
  );

  test("follows the system without storage", () => {
    const win = fakeWindow({ brokenStorage: true, systemDark: true });
    boot(win);

    expect(win.classes()).toEqual(["dark" satisfies ThemeChoice]);
  });
});
