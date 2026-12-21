import { expect, type Page, type Route, test } from "@playwright/test";
import type { components } from "@seeband/api-client";

import { chart, show } from "./support/fit-screen";
import { serveModels } from "./support/models";

// Playwright's own `test`, not the one in support/test.ts: the page's batch reaches these routes
// as it is, and each test answers it as the API might.

type BatchRequest = components["schemas"]["CalcBatchRequest"];
type BatchItem = components["schemas"]["CalcBatchResponse"]["results"][number];
type Kind = BatchRequest["kinds"][number];

const CURVES: Partial<Record<Kind, Record<string, number[]>>> = {
  chemical_potential: { chemical_potential_k: [-100, -150, -200] },
  seebeck_by_band: {
    seebeck_band_1_v_per_k: [2e-4, 3e-4, 2e-4],
    seebeck_band_2_v_per_k: [-1e-4, -1e-4, -5e-5],
  },
};

const curve = (kind: Kind): BatchItem => ({
  kind,
  status: 200,
  result: {
    temperature_k: [100, 300, 500],
    curves: CURVES[kind] ?? {},
    known_issues: [],
    rmse: {},
  },
});

const failed = (kind: Kind): BatchItem => ({
  kind,
  status: 422,
  error: {
    code: "calculation_failed",
    message:
      "The calculation has no result for these parameters and temperatures",
    details: [],
  },
});

type Answer = (
  route: Route,
  body: BatchRequest,
  index: number,
) => Promise<void>;

/** Opens the fit screen with μ in chart 2 and the band contributions in chart 3. */
const open = async (page: Page, answer: Answer) => {
  await serveModels(page);
  const bodies: BatchRequest[] = [];
  await page.route("**/api/calc/batch", (route) => {
    const body = route.request().postDataJSON() as BatchRequest;
    bodies.push(body);

    return answer(route, body, bodies.length - 1);
  });
  await page.goto("/fit");
  await expect(page.getByRole("slider", { name: "EF" })).toBeVisible();
  await show(page, "Chemical potential μ(T)", 2);
  await show(page, "Band contributions", 3);

  return bodies;
};

const lines = (page: Page, index: number) =>
  chart(page, index).locator(".scatterlayer .trace path.js-line");
const asked = (bodies: BatchRequest[]) => bodies.flatMap(({ kinds }) => kinds);

test("derived charts ask in one batch, and each item draws in any order beside an error", async ({
  page,
}) => {
  const bodies = await open(page, (route, body) =>
    route.fulfill({
      json: {
        results: [...body.kinds]
          .reverse()
          .map((kind) =>
            kind === "chemical_potential" ? failed(kind) : curve(kind),
          ),
      },
    }),
  );

  await expect(lines(page, 3)).toHaveCount(3);
  await expect(chart(page, 2).getByRole("alert")).toContainText(
    "The calculation has no result for these parameters.",
  );
  await expect(lines(page, 2)).toHaveCount(0);
  expect(new Set(asked(bodies))).toEqual(
    new Set(["chemical_potential", "seebeck_by_band"]),
  );
  for (const body of bodies) {
    expect(body).not.toHaveProperty("kind");
  }

  // A new value asks for both kinds again, in one request.
  const before = bodies.length;
  await page.getByRole("slider", { name: "Eg" }).press("ArrowRight");
  await expect.poll(() => bodies.length).toBe(before + 1);
  expect(bodies.at(-1)?.kinds).toEqual([
    "chemical_potential",
    "seebeck_by_band",
  ]);
  await page.waitForTimeout(400);
  expect(bodies).toHaveLength(before + 1);
  await expect(lines(page, 3)).toHaveCount(3);
  await expect(chart(page, 2).getByRole("alert")).toBeVisible();
});

test("a tab removed sends nothing, and one shown again asks for its kind alone", async ({
  page,
}) => {
  const bodies = await open(page, (route, body) =>
    route.fulfill({ json: { results: body.kinds.map(curve) } }),
  );
  await expect(lines(page, 2)).toHaveCount(1);
  await expect(lines(page, 3)).toHaveCount(3);
  const before = bodies.length;

  await show(page, "Seebeck S(T)", 3);
  await page.waitForTimeout(400);
  expect(bodies).toHaveLength(before);

  await show(page, "Band contributions", 3);
  await expect.poll(() => bodies.length).toBe(before + 1);
  expect(bodies.at(-1)?.kinds).toEqual(["seebeck_by_band"]);
  await expect(lines(page, 3)).toHaveCount(3);
  await expect(lines(page, 2)).toHaveCount(1);
});

test("a whole batch refused with Retry-After tries again by itself", async ({
  page,
}) => {
  let refuse = true;
  const bodies = await open(page, (route, body) => {
    if (refuse) {
      refuse = false;

      return route.fulfill({
        status: 429,
        headers: { "Retry-After": "1" },
        json: {
          code: "client_calc_limit",
          message: "At most 4 calculations of one client at once",
          details: [],
        },
      });
    }

    return route.fulfill({ json: { results: body.kinds.map(curve) } });
  });

  await expect(chart(page, 2).getByRole("alert")).toContainText(
    "Trying again shortly",
  );
  await expect(lines(page, 2)).toHaveCount(1, { timeout: 4000 });
  await expect(lines(page, 3)).toHaveCount(3);
  await expect(chart(page, 2).getByRole("alert")).toHaveCount(0);
  expect(new Set(asked(bodies))).toEqual(
    new Set(["chemical_potential", "seebeck_by_band"]),
  );
});
