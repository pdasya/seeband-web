import { type Route, test as base } from "@playwright/test";
import type { components } from "@seeband/api-client";

type BatchRequest = components["schemas"]["CalcBatchRequest"];

interface Answer {
  status: number;
  headers: Record<string, string>;
  text: string;
}

// The API answers a refused or failed kind inside the batch, and anything else for all of them.
const KIND_STATUSES = new Set([200, 422]);

/**
 * Answers `POST /api/calc/batch` as the API does, from one `POST /api/calc` for each kind sent by
 * the page, so that each test's own handling of `/api/calc`, mocked or real, answers every kind.
 */
const splitBatch = async (route: Route): Promise<void> => {
  const request = route.request();
  const { kinds, ...inputs } = request.postDataJSON() as BatchRequest;
  let answers: Answer[];
  try {
    answers = await request
      .frame()
      .page()
      .evaluate(
        async (batch) =>
          Promise.all(
            batch.kinds.map(async (kind) => {
              const response = await fetch("/api/calc", {
                method: "POST",
                headers: { "content-type": "application/json" },
                body: JSON.stringify({ ...batch.inputs, kind }),
              });

              return {
                status: response.status,
                headers: Object.fromEntries(response.headers),
                text: await response.text(),
              };
            }),
          ),
        { inputs, kinds },
      );
  } catch {
    // A kind's request failed to reach anything, or the page has gone.
    await route.abort().catch(() => undefined);

    return;
  }
  const whole = answers.find(({ status }) => !KIND_STATUSES.has(status));

  if (whole !== undefined) {
    await route.fulfill({
      status: whole.status,
      headers: whole.headers,
      body: whole.text,
    });

    return;
  }
  await route.fulfill({
    json: {
      results: answers.map(({ status, text }, index) => ({
        kind: kinds[index],
        status,
        ...(status === 200
          ? { result: JSON.parse(text) as unknown }
          : { error: JSON.parse(text) as unknown }),
      })),
    },
  });
};

/**
 * Playwright's `test`, with the calc batch answered from each kind's own request. Specs against
 * the real API, and `calc-batch.spec.ts`, use Playwright's own, so that the batch reaches its
 * route.
 */
export const test = base.extend({
  context: async ({ context }, provide) => {
    await context.route("**/api/calc/batch", splitBatch);
    await provide(context);
  },
});

export { expect } from "@playwright/test";
