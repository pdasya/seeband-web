/**
 * In memory only; nothing leaves the page from here except as the user sends a report. Bodies are
 * kept without their measured values (`redactBody`), as a report is published.
 */

import { redactBody } from "../lib/redact";

export interface NetworkEntry {
  startedAt: string;
  method: string;
  url: string;
  status: number | null;
  statusText: string;
  durationMs: number | null;
  requestBody: string | null;
  requestType: string | null;
  responseBody: string | null;
  responseType: string | null;
  error: string | null;
}

export interface ConsoleEntry {
  time: string;
  level: "error" | "warn" | "uncaught" | "rejection";
  message: string;
}

export const MAX_NETWORK_ENTRIES = 30;
const MAX_CONSOLE_ENTRIES = 100;
/** Per body, so that a report with bodies stays under the server's 4 MB per file. */
export const MAX_BODY_CHARACTERS = 50_000;
const MAX_MESSAGE_CHARACTERS = 4_000;
// The report itself is not worth recording, and would hold the previous one.
const IGNORED_PATHS = ["/api/feedback"];

const truncated = (text: string, limit: number): string =>
  text.length <= limit
    ? text
    : `${text.slice(0, limit)}… [${String(text.length - limit)} characters cut]`;

const describe = (value: unknown): string => {
  try {
    if (value instanceof Error) {
      return value.stack ?? `${value.name}: ${value.message}`;
    }

    if (typeof value === "string") {
      return value;
    }
    try {
      return JSON.stringify(value) ?? String(value);
    } catch {
      return String(value);
    }
  } catch {
    // An object with no prototype has no `toString`, and a circular one no JSON.
    return "[unprintable]";
  }
};

/** Larger answers, or ones that are not text, are recorded without their body. */
const MAX_READ_BYTES = 1_000_000;
const TEXT_TYPE = /json|text|xml|csv/i;

/** Reads no further than `limit`, so a large answer is not held whole a second time. */
const readLimited = async (
  response: Response,
  limit: number,
): Promise<string> => {
  const reader = response.body?.getReader();

  if (reader === undefined) {
    return "";
  }
  const decoder = new TextDecoder();
  let text = "";
  for (;;) {
    const { done, value } = await reader.read();

    if (done) {
      return text + decoder.decode();
    }
    text += decoder.decode(value, { stream: true });

    if (text.length > limit) {
      // Not awaited: a copy's cancel settles only once the app's own reader is done too.
      reader.cancel().catch(() => undefined);

      return text;
    }
  }
};

const INSTALLED = Symbol.for("seeband.feedbackRecorder");
const EARLY = Symbol.for("seeband.feedbackEarly");

export interface FeedbackRecorder {
  readonly network: NetworkEntry[];
  readonly console: ConsoleEntry[];
  addNetwork: (entry: NetworkEntry) => void;
  addConsole: (
    level: ConsoleEntry["level"],
    values: readonly unknown[],
  ) => void;
  wrapFetch: (original: typeof fetch, origin: string) => typeof fetch;
  install: (target: Window & typeof globalThis) => void;
}

const pushLimited = <T>(list: T[], entry: T, limit: number): void => {
  list.push(entry);

  if (list.length > limit) {
    list.splice(0, list.length - limit);
  }
};

const consoleEntry = (
  level: ConsoleEntry["level"],
  values: readonly unknown[],
): ConsoleEntry => ({
  time: new Date().toISOString(),
  level,
  message: truncated(values.map(describe).join(" "), MAX_MESSAGE_CHARACTERS),
});

// A body over the limit is not parsed on the page's thread, and is kept as its length.
const keptBody = (body: string): string =>
  body.length > MAX_READ_BYTES
    ? `[over ${String(MAX_READ_BYTES)} characters, omitted]`
    : truncated(redactBody(body), MAX_BODY_CHARACTERS);

/**
 * openapi-fetch sends a `Request`, whose body is not in `init`: read from a copy, so the app's own
 * request is untouched. A body that cannot be read is left out.
 */
const keepRequestBody = (
  entry: NetworkEntry,
  input: Parameters<typeof fetch>[0],
): void => {
  if (
    entry.requestBody !== null ||
    typeof input !== "object" ||
    !("clone" in input) ||
    input.body === null
  ) {
    return;
  }
  let copy: Request;
  try {
    // A body already read cannot be copied, and the app's own request must still go.
    copy = input.clone();
  } catch {
    return;
  }
  copy
    .text()
    .then((text) => {
      entry.requestBody = keptBody(text);
    })
    .catch(() => undefined);
};

const networkEntry = (
  input: Parameters<typeof fetch>[0],
  init: Parameters<typeof fetch>[1],
  url: URL,
): NetworkEntry => {
  const isRequest = typeof input === "object" && "method" in input;
  const body = typeof init?.body === "string" ? init.body : null;

  return {
    startedAt: new Date().toISOString(),
    method: init?.method ?? (isRequest ? input.method : "GET"),
    url: url.pathname + url.search,
    status: null,
    statusText: "",
    durationMs: null,
    requestBody: body === null ? null : keptBody(body),
    requestType:
      new Headers(init?.headers).get("content-type") ??
      (isRequest ? input.headers.get("content-type") : null),
    responseBody: null,
    responseType: null,
    error: null,
  };
};

const recordedUrl = (
  input: Parameters<typeof fetch>[0],
  origin: string,
): URL | null => {
  const isRequest = typeof input === "object" && "method" in input;
  const href =
    typeof input === "string" ? input : isRequest ? input.url : input.href;
  const url = new URL(href, origin);

  return url.origin !== origin ||
    !url.pathname.startsWith("/api/") ||
    IGNORED_PATHS.includes(url.pathname)
    ? null
    : url;
};

// A fit's stream lasts as long as the fit, and its reader owns it. Large or binary answers
// are left out.
const keepResponseBody = (entry: NetworkEntry, response: Response): void => {
  const length = Number(response.headers.get("content-length") ?? "0");

  if (
    entry.responseType?.includes("text/event-stream") ||
    !TEXT_TYPE.test(entry.responseType ?? "") ||
    length > MAX_READ_BYTES
  ) {
    return;
  }
  readLimited(response.clone(), MAX_READ_BYTES)
    .then((text) => {
      // Whole, so that its data can be found and left out before it is cut to size.
      entry.responseBody =
        text.length > MAX_READ_BYTES
          ? `[over ${String(MAX_READ_BYTES)} characters, omitted]`
          : truncated(redactBody(text), MAX_BODY_CHARACTERS);
    })
    .catch(() => undefined);
};

const recordingFetch =
  (
    recorder: FeedbackRecorder,
    original: typeof fetch,
    origin: string,
  ): typeof fetch =>
  async (input, init) => {
    const url = recordedUrl(input, origin);

    if (url === null) {
      return original(input, init);
    }
    const entry = networkEntry(input, init, url);
    keepRequestBody(entry, input);
    recorder.addNetwork(entry);
    const started = performance.now();
    try {
      const response = await original(input, init);
      entry.durationMs = Math.round(performance.now() - started);
      entry.status = response.status;
      entry.statusText = response.statusText;
      entry.responseType = response.headers.get("content-type");
      keepResponseBody(entry, response);

      return response;
    } catch (error) {
      entry.durationMs = Math.round(performance.now() - started);
      entry.error = describe(error);
      throw error;
    }
  };

const install = (
  recorder: FeedbackRecorder,
  target: Window & typeof globalThis,
): void => {
  const marked = target as unknown as Record<symbol, boolean | undefined>;

  if (marked[INSTALLED] === true) {
    return;
  }
  marked[INSTALLED] = true;
  // What the site's widget kept before this started (app/entrypoint/feedback-widget.tsx).
  const early = (target as unknown as Record<symbol, unknown>)[EARLY];

  if (Array.isArray(early)) {
    for (const { level, values } of early as {
      level: ConsoleEntry["level"];
      values: unknown[];
    }[]) {
      recorder.addConsole(level, values);
    }
    early.length = 0;
  }
  const original = target.fetch.bind(target);
  target.fetch = recorder.wrapFetch(original, target.location.origin);
  for (const level of ["error", "warn"] as const) {
    const write = target.console[level].bind(target.console);
    target.console[level] = (...values: unknown[]) => {
      try {
        recorder.addConsole(level, values);
      } catch {
        // Recording must never stop the app's own message.
      }
      write(...values);
    };
  }
  target.addEventListener("error", (event) => {
    recorder.addConsole("uncaught", [event.error ?? event.message]);
  });
  target.addEventListener("unhandledrejection", (event) => {
    recorder.addConsole("rejection", [event.reason]);
  });
};

export const createFeedbackRecorder = (): FeedbackRecorder => {
  const recorder: FeedbackRecorder = {
    network: [],
    console: [],
    addNetwork: (entry) => {
      pushLimited(recorder.network, entry, MAX_NETWORK_ENTRIES);
    },
    addConsole: (level, values) => {
      pushLimited(
        recorder.console,
        consoleEntry(level, values),
        MAX_CONSOLE_ENTRIES,
      );
    },
    wrapFetch: (original, origin) => recordingFetch(recorder, original, origin),
    install: (target) => {
      install(recorder, target);
    },
  };

  return recorder;
};

export const feedbackRecorder = createFeedbackRecorder();

const harRequest = (entry: NetworkEntry, bodies: boolean, origin: string) => ({
  method: entry.method,
  url: origin + entry.url,
  httpVersion: "HTTP/1.1",
  headers: [],
  queryString: [],
  cookies: [],
  headersSize: -1,
  bodySize: entry.requestBody?.length ?? 0,
  ...(entry.requestBody === null
    ? {}
    : {
        postData: {
          mimeType: entry.requestType ?? "",
          text: bodies ? entry.requestBody : "",
        },
      }),
});

const harResponse = (entry: NetworkEntry, bodies: boolean) => ({
  status: entry.status ?? 0,
  statusText: entry.statusText,
  httpVersion: "HTTP/1.1",
  headers: [],
  cookies: [],
  content: {
    size: entry.responseBody?.length ?? 0,
    mimeType: entry.responseType ?? "",
    ...(bodies && entry.responseBody !== null
      ? { text: entry.responseBody }
      : {}),
  },
  redirectURL: "",
  headersSize: -1,
  bodySize: entry.responseBody?.length ?? -1,
  ...(entry.error === null ? {} : { _error: entry.error }),
});

/** The recorded calls as a HAR 1.2 log. Without `bodies`, it says only how long each body was. */
export const toHar = (
  entries: readonly NetworkEntry[],
  bodies: boolean,
  origin: string,
  version: string,
): object => ({
  log: {
    version: "1.2",
    creator: { name: "SeeBand Web feedback", version },
    comment: bodies
      ? "Recorded by the app, not the browser: its last calls to /api, bodies cut at 50000 characters."
      : "Recorded by the app, not the browser: its last calls to /api, without bodies.",
    entries: entries.map((entry) => ({
      startedDateTime: entry.startedAt,
      time: entry.durationMs ?? 0,
      request: harRequest(entry, bodies, origin),
      response: harResponse(entry, bodies),
      cache: {},
      timings: { send: 0, wait: entry.durationMs ?? 0, receive: 0 },
    })),
  },
});

export const consoleText = (entries: readonly ConsoleEntry[]): string =>
  entries
    .map((entry) => `${entry.time} [${entry.level}] ${entry.message}`)
    .join("\n");
