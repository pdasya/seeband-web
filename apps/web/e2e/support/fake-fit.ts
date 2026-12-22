import type { Locator, Page } from "@playwright/test";

interface FitBody {
  fit_mode: string;
  start: Record<string, number>;
  measurements: Record<string, unknown>;
  bounds?: Partial<Record<string, { lower: number; upper: number }>>;
  held?: string[];
  band_1_degeneracy?: number;
  band_2_degeneracy?: number;
}

declare global {
  interface Window {
    fitTest: {
      bodies: FitBody[];
      aborted: number;
      send: (event: object) => void;
      end: () => void;
      fail: () => void;
      refuse: { status: number; body: object } | null;
    };
  }
}

/**
 * Presses Run fit, and accepts the bounds and multiplicities as shown if it asks for them (#260),
 * as a researcher who has checked them would, for tests about something else.
 */
export const clickRun = async (scope: Page | Locator) => {
  const page = "page" in scope ? scope.page() : scope;
  await scope.getByRole("button", { name: "Run fit", exact: true }).click();
  const accept = page
    .getByRole("dialog", { name: "Accept the fit assumptions" })
    .getByRole("button", { name: "Accept and run fit" });

  if (await accept.isVisible()) {
    await accept.click();
  }
};

/** A fake `POST /api/fit`, whose stream the test feeds event by event. */
export const fakeFit = async (page: Page) => {
  await page.addInitScript(() => {
    const encoder = new TextEncoder();
    let stream: ReadableStreamDefaultController<Uint8Array> | null = null;
    const state: Window["fitTest"] = {
      bodies: [],
      aborted: 0,
      refuse: null,
      send: (event) => {
        stream?.enqueue(encoder.encode(`data: ${JSON.stringify(event)}\n\n`));
      },
      end: () => {
        stream?.close();
      },
      fail: () => {
        stream?.error(new TypeError("lost"));
      },
    };
    window.fitTest = state;
    const realFetch = window.fetch.bind(window);
    window.fetch = (input, init) => {
      const url = typeof input === "string" ? input : (input as Request).url;

      if (!url.endsWith("/api/fit")) {
        return realFetch(input, init);
      }
      state.bodies.push(JSON.parse(String(init?.body)) as FitBody);

      if (state.refuse !== null) {
        return Promise.resolve(
          new Response(JSON.stringify(state.refuse.body), {
            status: state.refuse.status,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      init?.signal?.addEventListener("abort", () => {
        state.aborted += 1;
      });
      const body = new ReadableStream<Uint8Array>({
        start: (controller) => {
          stream = controller;
          init?.signal?.addEventListener("abort", () => {
            controller.error(new DOMException("Aborted", "AbortError"));
          });
        },
      });

      return Promise.resolve(
        new Response(body, {
          headers: { "Content-Type": "text/event-stream" },
        }),
      );
    };
  });
};
