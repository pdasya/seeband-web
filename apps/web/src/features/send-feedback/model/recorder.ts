/** In memory only; nothing leaves the page from here except as the user sends a report. */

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

type FetchInput = Parameters<typeof fetch>[0];
type FetchInit = Parameters<typeof fetch>[1];

const isRequest = (input: FetchInput): input is Request =>
  typeof input === "object" && "method" in input;

const requestHref = (input: FetchInput): string => {
  if (typeof input === "string") return input;

  return isRequest(input) ? input.url : input.href;
};

const isRecorded = (url: URL, origin: string): boolean =>
  url.origin === origin &&
  url.pathname.startsWith("/api/") &&
  !IGNORED_PATHS.includes(url.pathname);

const requestEntry = (
  input: FetchInput,
  init: FetchInit,
  url: URL,
): NetworkEntry => {
  const body = typeof init?.body === "string" ? init.body : null;

  return {
    startedAt: new Date().toISOString(),
    method: init?.method ?? (isRequest(input) ? input.method : "GET"),
    url: url.pathname + url.search,
    status: null,
    statusText: "",
    durationMs: null,
    requestBody: body === null ? null : truncated(body, MAX_BODY_CHARACTERS),
    requestType: new Headers(init?.headers).get("content-type"),
    responseBody: null,
    responseType: null,
    error: null,
  };
};

/** A fit's stream lasts as long as the fit, and its reader owns it. Large or binary answers are left out. */
const readsBody = (responseType: string | null, length: number): boolean =>
  !responseType?.includes("text/event-stream") &&
  TEXT_TYPE.test(responseType ?? "") &&
  length <= MAX_READ_BYTES;

const recordResponse = (
  entry: NetworkEntry,
  response: Response,
  started: number,
): void => {
  entry.durationMs = Math.round(performance.now() - started);
  entry.status = response.status;
  entry.statusText = response.statusText;
  entry.responseType = response.headers.get("content-type");
  const length = Number(response.headers.get("content-length") ?? "0");

  if (readsBody(entry.responseType, length)) {
    readLimited(response.clone(), MAX_BODY_CHARACTERS)
      .then((text) => {
        // Read no further than the limit, so only the cut is known, not the full length.
        entry.responseBody =
          text.length > MAX_BODY_CHARACTERS
            ? `${text.slice(0, MAX_BODY_CHARACTERS)}… [cut at ${String(MAX_BODY_CHARACTERS)} characters]`
            : text;
      })
      .catch(() => undefined);
  }
};

export class FeedbackRecorder {
  readonly network: NetworkEntry[] = [];
  readonly console: ConsoleEntry[] = [];

  private push<T>(list: T[], entry: T, limit: number): void {
    list.push(entry);

    if (list.length > limit) {
      list.splice(0, list.length - limit);
    }
  }

  addNetwork(entry: NetworkEntry): void {
    this.push(this.network, entry, MAX_NETWORK_ENTRIES);
  }

  addConsole(level: ConsoleEntry["level"], values: readonly unknown[]): void {
    this.push(
      this.console,
      {
        time: new Date().toISOString(),
        level,
        message: truncated(
          values.map(describe).join(" "),
          MAX_MESSAGE_CHARACTERS,
        ),
      },
      MAX_CONSOLE_ENTRIES,
    );
  }

  wrapFetch(original: typeof fetch, origin: string): typeof fetch {
    return async (input, init) => {
      const url = new URL(requestHref(input), origin);

      if (!isRecorded(url, origin)) {
        return original(input, init);
      }
      const entry = requestEntry(input, init, url);
      this.addNetwork(entry);
      const started = performance.now();
      try {
        const response = await original(input, init);
        recordResponse(entry, response, started);

        return response;
      } catch (error) {
        entry.durationMs = Math.round(performance.now() - started);
        entry.error = describe(error);
        throw error;
      }
    };
  }

  install(target: Window & typeof globalThis): void {
    const marked = target as unknown as Record<symbol, boolean | undefined>;

    if (marked[INSTALLED] === true) {
      return;
    }
    marked[INSTALLED] = true;
    const original = target.fetch.bind(target);
    target.fetch = this.wrapFetch(original, target.location.origin);
    for (const level of ["error", "warn"] as const) {
      const write = target.console[level].bind(target.console);
      target.console[level] = (...values: unknown[]) => {
        try {
          this.addConsole(level, values);
        } catch {
          // Recording must never stop the app's own message.
        }
        write(...values);
      };
    }
    target.addEventListener("error", (event) => {
      this.addConsole("uncaught", [event.error ?? event.message]);
    });
    target.addEventListener("unhandledrejection", (event) => {
      this.addConsole("rejection", [event.reason]);
    });
  }
}

export const feedbackRecorder = new FeedbackRecorder();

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
