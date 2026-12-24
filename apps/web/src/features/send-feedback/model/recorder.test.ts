import { describe, expect, test, vi } from "vitest";

import {
  consoleText,
  createFeedbackRecorder,
  MAX_BODY_CHARACTERS,
  MAX_NETWORK_ENTRIES,
  toHar,
} from "./recorder";

const ORIGIN = "https://seeband.test";

const answer = (body: string, type = "application/json", status = 200) =>
  new Response(body, { status, headers: { "Content-Type": type } });

describe("the network record", () => {
  test("keeps calls to /api with their bodies but no measured values, and passes others untouched", async () => {
    const recorder = createFeedbackRecorder();
    const original = vi.fn(() => Promise.resolve(answer('{"ok":true}')));
    const wrapped = recorder.wrapFetch(original, ORIGIN);

    await wrapped("/api/calc", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: '{"model":"spb","t":[300,400],"text":"T S\\n300 1"}',
    });
    await wrapped("https://elsewhere.test/api/x");
    await wrapped("/api/feedback", { method: "POST", body: "{}" });
    await vi.waitFor(() => {
      expect(recorder.network[0]?.responseBody).toBe('{"ok":true}');
    });

    expect(original).toHaveBeenCalledTimes(3);
    expect(recorder.network).toHaveLength(1);
    expect(recorder.network[0]).toMatchObject({
      method: "POST",
      url: "/api/calc",
      status: 200,
      requestBody:
        '{"model":"spb","t":"[2 values omitted]","text":"[9 characters omitted]"}',
      requestType: "application/json",
      error: null,
    });
  });

  test("does not read a fit's stream", async () => {
    const recorder = createFeedbackRecorder();
    const stream = answer("data: 1\n\n", "text/event-stream");
    const wrapped = recorder.wrapFetch(() => Promise.resolve(stream), ORIGIN);

    const response = await wrapped("/api/fit", { method: "POST" });

    expect(await response.text()).toBe("data: 1\n\n");
    expect(recorder.network[0]?.responseBody).toBeNull();
  });

  test("records a failure and throws it on", async () => {
    const recorder = createFeedbackRecorder();
    const wrapped = recorder.wrapFetch(
      () => Promise.reject(new TypeError("Failed to fetch")),
      ORIGIN,
    );

    await expect(wrapped("/api/models")).rejects.toThrow("Failed to fetch");
    expect(recorder.network[0]?.status).toBeNull();
    expect(recorder.network[0]?.error).toContain("Failed to fetch");
  });

  test("keeps only the last calls, and a body that is not JSON only as its length", async () => {
    const recorder = createFeedbackRecorder();
    const wrapped = recorder.wrapFetch(
      () => Promise.resolve(answer("")),
      ORIGIN,
    );

    for (let call = 0; call < MAX_NETWORK_ENTRIES + 5; call += 1) {
      await wrapped(`/api/calc?n=${String(call)}`, {
        method: "POST",
        body: "x".repeat(MAX_BODY_CHARACTERS + 10),
      });
    }

    expect(recorder.network).toHaveLength(MAX_NETWORK_ENTRIES);
    expect(recorder.network[0]?.url).toBe("/api/calc?n=5");
    expect(recorder.network[0]?.requestBody).toBe(
      `[${String(MAX_BODY_CHARACTERS + 10)} characters omitted]`,
    );
  });
});

describe("a request sent as a Request, as openapi-fetch sends it", () => {
  test("keeps its body without measured values, and leaves the request as it was", async () => {
    const recorder = createFeedbackRecorder();
    const original = vi.fn((request: Request) =>
      request.text().then(() => answer('{"rmse":{"seebeck":{"value":1.5}}}')),
    );
    const wrapped = recorder.wrapFetch(
      original as unknown as typeof fetch,
      ORIGIN,
    );
    const body = JSON.stringify({
      model: "dpb",
      measurements: { seebeck: { temperature_k: [300], values: [1e-4] } },
    });

    await wrapped(
      new Request(`${ORIGIN}/api/calc`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body,
      }),
    );
    await vi.waitFor(() => {
      expect(recorder.network[0]?.requestBody).not.toBeNull();
    });

    expect(original).toHaveBeenCalledTimes(1);
    expect(recorder.network[0]).toMatchObject({
      requestType: "application/json",
      requestBody: JSON.stringify({
        model: "dpb",
        measurements: {
          seebeck: {
            temperature_k: "[1 values omitted]",
            values: "[1 values omitted]",
          },
        },
      }),
    });
  });
});

describe("bodies that are large, binary or long", () => {
  test("are left out, or kept as their length", async () => {
    const recorder = createFeedbackRecorder();
    const answers = [
      new Response("x".repeat(10), {
        headers: { "Content-Type": "application/zip" },
      }),
      new Response("{}", {
        headers: {
          "Content-Type": "application/json",
          "Content-Length": "2000000",
        },
      }),
      new Response("z".repeat(MAX_BODY_CHARACTERS + 100), {
        headers: { "Content-Type": "text/plain" },
      }),
    ];
    const wrapped = recorder.wrapFetch(
      () => Promise.resolve(answers.shift() ?? answer("")),
      ORIGIN,
    );

    for (let call = 0; call < 3; call += 1) {
      await wrapped("/api/export");
    }
    await vi.waitFor(() => {
      expect(recorder.network[2]?.responseBody).not.toBeNull();
    });

    expect(recorder.network[0]?.responseBody).toBeNull();
    expect(recorder.network[1]?.responseBody).toBeNull();
    // Not JSON, so only its length.
    expect(recorder.network[2]?.responseBody).toBe(
      `[${String(MAX_BODY_CHARACTERS + 100)} characters omitted]`,
    );
  });
});

describe("the console record", () => {
  test("keeps errors, warnings and uncaught errors, and still writes them", () => {
    const recorder = createFeedbackRecorder();
    const target = new EventTarget() as unknown as Window & typeof globalThis;
    const error = vi.fn();
    const warn = vi.fn();
    Object.assign(target, {
      fetch: () => Promise.resolve(answer("")),
      location: { origin: ORIGIN },
      console: { error, warn },
    });

    recorder.install(target);
    target.console.error("broken", { code: 1 });
    target.console.warn("careful");
    target.dispatchEvent(
      Object.assign(new Event("error"), { error: new Error("boom") }),
    );

    expect(error).toHaveBeenCalledWith("broken", { code: 1 });
    expect(warn).toHaveBeenCalledWith("careful");
    expect(recorder.console.map((entry) => entry.level)).toEqual([
      "error",
      "warn",
      "uncaught",
    ]);
    expect(recorder.console[0]?.message).toBe('broken {"code":1}');
    expect(recorder.console[2]?.message).toContain("boom");
    expect(consoleText(recorder.console)).toMatch(/\[warn\] careful/);

    // A value that cannot be printed is recorded as such, and the app's own call goes on.
    const bare = Object.create(null) as object;
    (bare as { self?: object }).self = bare;
    target.console.error(bare);
    expect(error).toHaveBeenLastCalledWith(bare);
    expect(recorder.console.at(-1)?.message).toBe("[unprintable]");

    // Installed once, however often asked.
    const before = target.console.error;
    recorder.install(target);
    expect(target.console.error).toBe(before);
  });
});

describe("the HAR file", () => {
  const entries = [
    {
      startedAt: "2026-12-06T10:00:00.000Z",
      method: "POST",
      url: "/api/calc",
      status: 422,
      statusText: "Unprocessable",
      durationMs: 12,
      requestBody: '{"values":[1e-4]}',
      requestType: "application/json",
      responseBody: '{"code":"invalid_calculation"}',
      responseType: "application/json",
      error: null,
    },
  ];

  test("without bodies, says only how long they were", () => {
    const har = JSON.stringify(toHar(entries, false, ORIGIN, "1.0.0"));

    expect(har).not.toContain("1e-4");
    expect(har).not.toContain("invalid_calculation");
    expect(har).toContain(`"url":"${ORIGIN}/api/calc"`);
    expect(har).toContain('"status":422');
    expect(har).toContain('"bodySize":17');
  });

  test("with bodies, holds them", () => {
    const har = toHar(entries, true, ORIGIN, "1.0.0") as {
      log: {
        version: string;
        entries: {
          request: { postData: { text: string } };
          response: { content: { text: string } };
        }[];
      };
    };

    expect(har.log.version).toBe("1.2");
    expect(har.log.entries[0]?.request.postData.text).toBe('{"values":[1e-4]}');
    expect(har.log.entries[0]?.response.content.text).toBe(
      '{"code":"invalid_calculation"}',
    );
  });
});
