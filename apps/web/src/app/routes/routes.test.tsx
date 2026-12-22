import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, within } from "@testing-library/react";
import {
  createMemoryRouter,
  type RouteObject,
  RouterProvider,
} from "react-router";
import { afterEach, expect, test, vi } from "vitest";

import { SESSION_STRINGS } from "@entities/session";
import {
  MESSAGES_STRINGS,
  PageErrorView,
  ShellErrorView,
} from "@pages/messages";
import { createQueryClient } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { type FitStatus, StatusBadge } from "@shared/ui/status-badge";
import { APP_SHELL_STRINGS, AppShell } from "@widgets/app-shell";

import { ROUTES } from "./routes";

afterEach(cleanup);

const renderAt = (path: string, routes: RouteObject[] = ROUTES) => {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );

  return router;
};

const currentLink = () => {
  const nav = screen.getByRole("navigation", {
    name: APP_SHELL_STRINGS.navigation.label,
  });

  return within(nav)
    .getAllByRole("link")
    .filter((link) => link.getAttribute("aria-current") === "page")
    .map((link) => link.textContent);
};

test("the root leads to the fit page", () => {
  const router = renderAt("/");

  expect(router.state.location.pathname).toBe("/fit");
  expect(
    screen.getByRole("heading", {
      level: 1,
      name: SESSION_STRINGS.fit.panelTitle,
    }),
  ).toBeTruthy();
});

test.each([
  ["/fit", APP_SHELL_STRINGS.navigation.fit, SESSION_STRINGS.fit.panelTitle],
  [
    "/results",
    APP_SHELL_STRINGS.navigation.results,
    SESSION_STRINGS.results.title,
  ],
])("%s has its heading and marks its link", async (path, link, heading) => {
  renderAt(path);

  expect(
    await screen.findByRole("heading", { level: 1, name: heading }),
  ).toBeTruthy();
  expect(currentLink()).toEqual([link]);
});

test("links to the public site leave the app's router", () => {
  renderAt("/fit");

  const overview = screen.getByRole("link", {
    name: APP_SHELL_STRINGS.navigation.overview,
  });
  const conventions = screen.getByRole("link", {
    name: APP_SHELL_STRINGS.navigation.conventions,
  });
  expect(overview.getAttribute("href")).toBe("/");
  expect(conventions.getAttribute("href")).toBe("/conventions/");
  expect(
    screen
      .getByRole("link", { name: APP_SHELL_STRINGS.navigation.guide })
      .getAttribute("href"),
  ).toBe("/guide/");
});

test("an unknown path has the not-found view inside the shell", () => {
  renderAt("/nothing");

  expect(
    screen.getByRole("heading", {
      level: 1,
      name: MESSAGES_STRINGS.notFound.title,
    }),
  ).toBeTruthy();
  expect(screen.getByRole("navigation")).toBeTruthy();
  expect(
    screen
      .getByRole("link", { name: MESSAGES_STRINGS.notFound.action })
      .getAttribute("href"),
  ).toBe("/fit");
});

test("the first thing to focus skips to the content", () => {
  renderAt("/fit");

  const skip = screen.getByRole("link", {
    name: APP_SHELL_STRINGS.skipToContent,
  });
  const main = screen.getByRole("main");
  expect(document.body.querySelector("a")).toBe(skip);
  expect(skip.getAttribute("href")).toBe(`#${main.id}`);
});

const Broken = (): never => {
  throw new Error("SECRET-VALUE");
};

const expectErrorViewWithNoDetails = () => {
  expect(
    screen.getByRole("heading", {
      level: 1,
      name: MESSAGES_STRINGS.error.title,
    }),
  ).toBeTruthy();
  expect(
    screen.getByRole("button", { name: MESSAGES_STRINGS.error.action }),
  ).toBeTruthy();
  expect(document.body.textContent).not.toContain("SECRET-VALUE");
};

test("a page that throws shows the error view inside the shell", () => {
  const silence = vi
    .spyOn(console, "error")
    .mockImplementation(() => undefined);

  renderAt("/", [
    {
      element: <AppShell />,
      errorElement: <ShellErrorView />,
      children: [
        {
          errorElement: <PageErrorView />,
          children: [{ index: true, element: <Broken /> }],
        },
      ],
    },
  ]);
  silence.mockRestore();

  expectErrorViewWithNoDetails();
  expect(screen.getByRole("navigation")).toBeTruthy();
});

test("a shell that throws still shows the error view", () => {
  const silence = vi
    .spyOn(console, "error")
    .mockImplementation(() => undefined);

  renderAt("/", [
    {
      element: <Broken />,
      errorElement: <ShellErrorView />,
      children: [
        {
          errorElement: <PageErrorView />,
          children: [{ index: true, element: null }],
        },
      ],
    },
  ]);
  silence.mockRestore();

  expectErrorViewWithNoDetails();
  expect(screen.queryByRole("navigation")).toBeNull();
});

test("the routes of the app use both error views", () => {
  const [shell] = ROUTES;
  const [pages] = shell?.children ?? [];

  expect(shell?.errorElement).toBeTruthy();
  expect(pages?.errorElement).toBeTruthy();
  expect(shell?.errorElement).not.toEqual(pages?.errorElement);
});

test("a move inside the app takes focus to the content, and the first page leaves it alone", async () => {
  const router = renderAt("/fit");
  const main = screen.getByRole("main");
  expect(document.activeElement).not.toBe(main);

  await act(() => router.navigate("/results"));

  expect(
    await screen.findByRole("heading", {
      level: 1,
      name: SESSION_STRINGS.results.title,
    }),
  ).toBeTruthy();
  expect(document.activeElement).toBe(main);
});

test.each(Object.keys(SHARED_STRINGS.status) as FitStatus[])(
  "status %s has its text",
  (status) => {
    render(<StatusBadge status={status} detail="7" />);

    expect(screen.getByText(`${SHARED_STRINGS.status[status]} 7`)).toBeTruthy();
  },
);
