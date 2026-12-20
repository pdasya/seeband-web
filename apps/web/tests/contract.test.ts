// @vitest-environment node
import { type ChildProcess, spawn } from "node:child_process";
import { createServer } from "node:net";

import { afterAll, beforeAll, describe, expect, test } from "vitest";

import { packageFile } from "@e2e/support/paths";
import {
  type ApiClient,
  createApiClient,
  type FitEvent,
  type Schema,
  streamFit,
  unwrap,
} from "@shared/api";

// The mock of A2, serving the contract, so that the client and the contract cannot drift apart.
const MOCK = packageFile("@seeband/api-client/mock");
const STARTUP_TIMEOUT_MS = 30_000;

let mock: ChildProcess;
let baseUrl: string;
let mockErrors = "";

const freePort = (): Promise<number> =>
  new Promise((resolve, reject) => {
    const server = createServer();
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      server.close(() => {
        resolve(
          typeof address === "object" && address !== null ? address.port : 0,
        );
      });
    });
  });

// openapi-fetch calls `fetch` with a `Request`, and `streamFit` with a URL and its options.
const client = (prefer?: string): ApiClient =>
  createApiClient({
    baseUrl,
    fetch: (input, init) => {
      const request = new Request(input, init);

      if (prefer) {
        request.headers.set("Prefer", prefer);
      }

      return fetch(request);
    },
  });

beforeAll(async () => {
  const port = await freePort();
  baseUrl = `http://127.0.0.1:${String(port)}`;
  mock = spawn(process.execPath, [MOCK], {
    env: { ...process.env, MOCK_PORT: String(port) },
    stdio: ["ignore", "ignore", "pipe"],
  });
  mock.stderr?.on("data", (chunk: Buffer) => {
    mockErrors += chunk.toString();
  });
  const deadline = Date.now() + STARTUP_TIMEOUT_MS;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(`${baseUrl}/api/health`);

      if (response.ok) {
        return;
      }
    } catch {
      // It has not started yet.
    }
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  throw new Error(`The mock did not start: ${mockErrors}`);
}, STARTUP_TIMEOUT_MS + 5_000);

afterAll(() => {
  mock.kill();
});

const FIT: Schema<"FitApiRequest"> = {
  model: "dpb",
  fit_mode: "dpb_s",
  start: { m_eff: 1.01 },
  min_temperature_k: 100,
  max_temperature_k: 500,
  measurements: { seebeck: { temperature_k: [100], values: [1e-4] } },
};

const events = async (prefer?: string): Promise<FitEvent[]> => {
  const found: FitEvent[] = [];
  for await (const event of streamFit(client(prefer), FIT)) {
    found.push(event);
  }

  return found;
};

describe("against the mock", () => {
  test("a fit gives its events, in three examples of the contract", async () => {
    const single = await events();
    expect(single.map((event) => event.type)).toEqual(["started", "done"]);

    const iterative = await events("example=iterative");
    expect(iterative.map((event) => event.type)).toEqual([
      "started",
      "iteration",
      "iteration",
      "done",
    ]);

    const failed = await events("example=fit_timeout");
    expect(failed.at(-1)).toMatchObject({
      type: "error",
      error: { code: "fit_timeout" },
    });
  });

  test("an error reaches the client in its form, with its hint", async () => {
    await expect(
      unwrap(client("code=429, example=rate_limited").GET("/api/health")),
    ).rejects.toMatchObject({
      status: 429,
      code: "rate_limited",
    });
    await expect(
      unwrap(
        client("code=429, example=rate_limited").POST("/api/guess", {
          body: {
            model: "dpb",
            temperature_k: [100],
            seebeck_v_per_k: [1e-4],
          },
        }),
      ),
    ).rejects.toMatchObject({ code: "rate_limited", retryAfterS: 5 });
    await expect(
      events("code=409, example=fit_mode_disabled"),
    ).rejects.toMatchObject({
      status: 409,
      code: "fit_mode_disabled",
    });
  });

  test("a request that breaks the contract lists its problems", async () => {
    await expect(
      unwrap(
        client().POST("/api/calc", {
          body: { model: "dpb" } as Schema<"CalcRequest">,
        }),
      ),
    ).rejects.toMatchObject({
      status: 422,
      code: "validation_error",
      details: expect.any(Array) as unknown,
    });
  });
});
