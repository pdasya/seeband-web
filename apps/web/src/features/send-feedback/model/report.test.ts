import { describe, expect, test } from "vitest";

import { createSessionStore } from "@entities/session";

import { appState } from "./app-state";
import {
  allowedName,
  feedbackRequest,
  fittedHar,
  generatedFiles,
  limitProblem,
  MAX_FILE_BYTES,
  toBase64,
} from "./report";

const decoder = new TextDecoder();

describe("a report", () => {
  const session = createSessionStore().getState();
  const state = appState(session, "/fit", "1.2.3");

  test("the app's state holds no measured or fitted value", () => {
    expect(state).toMatchObject({
      page: "/fit",
      app_version: "1.2.3",
      fit_status: "idle",
      loaded: {},
    });
    expect(JSON.stringify(state)).not.toMatch(
      /temperature_k|values|parameters/,
    );
  });

  test("every report holds the state, the requests with bodies and the console", () => {
    const files = generatedFiles({
      state,
      network: [
        {
          startedAt: "t",
          method: "POST",
          url: "/api/calc",
          status: 200,
          statusText: "OK",
          durationMs: 3,
          requestBody: '{"values":[1e-4]}',
          requestType: "application/json",
          responseBody: "{}",
          responseType: "application/json",
          error: null,
        },
      ],
      consoleEntries: [{ time: "t", level: "error", message: "boom" }],
      origin: "https://seeband.test",
      version: "1.2.3",
    });

    expect(files.map((file) => file.name)).toEqual([
      "app-state.json",
      "network.har",
      "console.log",
    ]);
    expect(decoder.decode(files[1]?.bytes)).toContain("1e-4");
    expect(decoder.decode(files[2]?.bytes)).toBe("t [error] boom\n");
  });

  test("checks the server's limits before sending", () => {
    const small = { name: "a", bytes: new Uint8Array(10) };
    const large = {
      name: "big.txt",
      bytes: new Uint8Array(MAX_FILE_BYTES + 1),
    };
    const half = { name: "half", bytes: new Uint8Array(2_800_000) };

    expect(limitProblem([small])).toBeNull();
    // Five of the user's own, beside the three every report adds.
    expect(limitProblem(Array.from({ length: 5 }, () => small))).toBeNull();
    expect(limitProblem(Array.from({ length: 6 }, () => small))).toEqual({
      kind: "too_many",
    });
    expect(limitProblem([large])).toEqual({
      kind: "too_large",
      name: "big.txt",
    });
    expect(limitProblem([half, half])).toEqual({ kind: "too_large_total" });
  });

  test("the HAR file gives up the oldest bodies, then the oldest calls, to fit", () => {
    const call = (n: number) => ({
      startedAt: String(n),
      method: "POST",
      url: `/api/calc?n=${String(n)}`,
      status: 200,
      statusText: "OK",
      durationMs: 1,
      requestBody: "x".repeat(10_000),
      requestType: "application/json",
      responseBody: "y".repeat(10_000),
      responseType: "application/json",
      error: null,
    });
    const network = [call(0), call(1), call(2)];
    const whole = fittedHar(network, 1_000_000, "https://s.test", "1");
    const fitted = decoder.decode(
      fittedHar(network, whole.length - 15_000, "https://s.test", "1"),
    );
    const har = JSON.parse(fitted) as {
      log: {
        comment: string;
        entries: { request: { postData?: { text: string } } }[];
      };
    };

    expect(har.log.entries).toHaveLength(3);
    expect(har.log.entries[0]?.request.postData).toBeUndefined();
    expect(har.log.entries[2]?.request.postData?.text).toHaveLength(10_000);
    expect(har.log.comment).toContain(
      "1 of the oldest calls lost their bodies",
    );

    const tiny = JSON.parse(
      decoder.decode(fittedHar(network, 1_500, "https://s.test", "1")),
    ) as { log: { entries: unknown[]; comment: string } };
    expect(tiny.log.entries.length).toBeLessThan(3);
    expect(tiny.log.comment).toMatch(/were left out/);
  });

  test("the generated files leave room for the user's", () => {
    const network = Array.from({ length: 30 }, (_, n) => ({
      startedAt: String(n),
      method: "POST",
      url: "/api/calc",
      status: 200,
      statusText: "OK",
      durationMs: 1,
      requestBody: '"'.repeat(50_000),
      requestType: "application/json",
      responseBody: '"'.repeat(50_000),
      responseType: "application/json",
      error: null,
    }));
    const files = generatedFiles({
      state,
      network,
      consoleEntries: [],
      origin: "https://s.test",
      version: "1",
      userBytes: 5_000_000,
    });
    const total = files.reduce((sum, file) => sum + file.bytes.length, 0);

    expect(total + 5_000_000).toBeLessThanOrEqual(6_000_000);
  });

  test("names the server takes", () => {
    expect(allowedName("seebeck.TXT")).toBe(true);
    expect(allowedName("seebeck")).toBe(true);
    expect(allowedName("shot.png")).toBe(true);
    expect(allowedName("tool.exe")).toBe(false);
    expect(allowedName("export.zip")).toBe(false);
  });

  test("encodes files as base64 and trims the fields", () => {
    const bytes = new TextEncoder().encode("300\t1e-4\n");

    expect(toBase64(bytes)).toBe(btoa("300\t1e-4\n"));
    expect(
      feedbackRequest(
        { kind: "bug", title: " T ", description: " D ", email: " a@b.org " },
        [{ name: "s.txt", bytes }],
        "/fit",
        "1.2.3",
      ),
    ).toEqual({
      kind: "bug",
      title: "T",
      description: "D",
      email: "a@b.org",
      page: "/fit",
      app_version: "1.2.3",
      attachments: [{ name: "s.txt", content_base64: btoa("300\t1e-4\n") }],
    });
  });
});
