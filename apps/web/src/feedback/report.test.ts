import { describe, expect, test } from "vitest";

import { appState } from "@/feedback/appState";
import {
  feedbackRequest,
  generatedFiles,
  limitProblem,
  MAX_FILE_BYTES,
  toBase64,
} from "@/feedback/report";
import { createSessionStore } from "@/session/store";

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
    const files = generatedFiles(
      state,
      [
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
      [{ time: "t", level: "error", message: "boom" }],
      "https://seeband.test",
      "1.2.3",
    );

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
    const half = { name: "half", bytes: new Uint8Array(3_100_000) };

    expect(limitProblem([small])).toBeNull();
    expect(limitProblem(Array.from({ length: 9 }, () => small))).toEqual({
      kind: "too_many",
    });
    expect(limitProblem([large])).toEqual({
      kind: "too_large",
      name: "big.txt",
    });
    expect(limitProblem([half, half])).toEqual({ kind: "too_large_total" });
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
