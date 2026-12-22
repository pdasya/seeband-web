import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { SESSION_STRINGS } from "@entities/session";
import { MESSAGES_STRINGS } from "@pages/messages";
import { createQueryClient } from "@shared/api";

const chunk = { failures: 0, gate: Promise.resolve() };

beforeEach(() => {
  chunk.failures = 0;
  chunk.gate = Promise.resolve();
  vi.resetModules();
  // Each test has its own chunk, which the registry would otherwise keep.
  vi.doMock("@pages/results", async (importOriginal) => {
    await chunk.gate;

    if (chunk.failures > 0) {
      chunk.failures -= 1;
      throw new TypeError("Failed to fetch dynamically imported module");
    }

    return importOriginal();
  });
});

afterEach(cleanup);

const renderAt = async (path: string) => {
  const { ROUTES } = await import("./routes");
  const router = createMemoryRouter(ROUTES, { initialEntries: [path] });
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );

  return router;
};

const holdChunk = (): (() => void) => {
  let release: () => void = () => undefined;
  chunk.gate = new Promise((resolve) => {
    release = resolve;
  });

  return () => {
    release();
  };
};

const fitPanel = () =>
  screen.getByRole("complementary", { name: SESSION_STRINGS.fit.panelTitle });

const resultsHeading = () =>
  screen.findByRole("heading", {
    level: 1,
    name: SESSION_STRINGS.results.title,
  });

test("a results chunk that failed once loads on the next visit", async () => {
  chunk.failures = 1;
  const silence = vi
    .spyOn(console, "error")
    .mockImplementation(() => undefined);
  const router = await renderAt("/fit");

  await act(() => router.navigate("/results"));
  expect(
    await screen.findByRole("heading", {
      level: 1,
      name: MESSAGES_STRINGS.error.title,
    }),
  ).toBeTruthy();
  silence.mockRestore();

  await act(() => router.navigate("/fit"));
  await act(() => router.navigate("/results"));

  expect(await resultsHeading()).toBeTruthy();
  expect(chunk.failures).toBe(0);
});

test("a move to the results and back while its chunk loads keeps the fit page mounted", async () => {
  const release = holdChunk();
  const router = await renderAt("/fit");
  const before = fitPanel();

  void router.navigate("/results");
  await act(() => router.navigate("/fit"));
  release();
  await act(() => chunk.gate);

  expect(router.state.location.pathname).toBe("/fit");
  expect(fitPanel()).toBe(before);

  await act(() => router.navigate("/results"));
  expect(await resultsHeading()).toBeTruthy();
});

test("a hard load of the results shows the shell until its chunk arrives", async () => {
  const release = holdChunk();
  await renderAt("/results");

  expect(await screen.findByRole("navigation")).toBeTruthy();
  expect(screen.getByRole("main").textContent).toBe("");

  release();
  expect(await resultsHeading()).toBeTruthy();
});
