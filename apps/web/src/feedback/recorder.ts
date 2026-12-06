/**
 * Keeps the app's last API calls and console errors in memory, for a feedback report.
 *
 * Nothing leaves the page from here. The feedback panel attaches them, with request and response
 * bodies, to every report.
 */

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
  /** Why there is no response, such as a network failure or a stop. */
  error: string | null;
}

export interface ConsoleEntry {
  time: string;
  level: "error" | "warn" | "uncaught" | "rejection";
  message: string;
}

export const MAX_NETWORK_ENTRIES = 30;
export const MAX_CONSOLE_ENTRIES = 100;
/** Per body, so that a report with bodies stays under the server's 4 MB per file. */
export const MAX_BODY_CHARACTERS = 50_000;
const MAX_MESSAGE_CHARACTERS = 4_000;
// The report itself is not worth recording, and would hold the previous one.
const IGNORED_PATHS = ["/api/feedback"];

function truncated(text: string, limit: number): string {
  return text.length <= limit
    ? text
    : `${text.slice(0, limit)}… [${String(text.length - limit)} characters cut]`;
}

function describe(value: unknown): string {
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
}

/** Larger answers, or ones that are not text, are recorded without their body. */
const MAX_READ_BYTES = 1_000_000;
const TEXT_TYPE = /json|text|xml|csv/i;

/**
 * At most `limit` characters of a body, read until then and no further, so that a large answer
 * is not held whole a second time.
 */
async function readLimited(response: Response, limit: number): Promise<string> {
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
}

// Marks a window whose fetch and console are already recorded.
const INSTALLED = Symbol.for("seeband.feedbackRecorder");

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

  /** Wraps `fetch` so that calls to `/api` are recorded. Returns the wrapped function. */
  wrapFetch(original: typeof fetch, origin: string): typeof fetch {
    return async (input, init) => {
      const isRequest = typeof input === "object" && "method" in input;
      const href =
        typeof input === "string" ? input : isRequest ? input.url : input.href;
      const url = new URL(href, origin);
      if (
        url.origin !== origin ||
        !url.pathname.startsWith("/api/") ||
        IGNORED_PATHS.includes(url.pathname)
      ) {
        return original(input, init);
      }
      const body = typeof init?.body === "string" ? init.body : null;
      const entry: NetworkEntry = {
        startedAt: new Date().toISOString(),
        method: init?.method ?? (isRequest ? input.method : "GET"),
        url: url.pathname + url.search,
        status: null,
        statusText: "",
        durationMs: null,
        requestBody:
          body === null ? null : truncated(body, MAX_BODY_CHARACTERS),
        requestType: new Headers(init?.headers).get("content-type"),
        responseBody: null,
        responseType: null,
        error: null,
      };
      this.addNetwork(entry);
      const started = performance.now();
      try {
        const response = await original(input, init);
        entry.durationMs = Math.round(performance.now() - started);
        entry.status = response.status;
        entry.statusText = response.statusText;
        entry.responseType = response.headers.get("content-type");
        // A fit's stream lasts as long as the fit, and its reader owns it. Large or binary answers
        // are left out.
        const length = Number(response.headers.get("content-length") ?? "0");
        if (
          !entry.responseType?.includes("text/event-stream") &&
          TEXT_TYPE.test(entry.responseType ?? "") &&
          length <= MAX_READ_BYTES
        ) {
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
        return response;
      } catch (error) {
        entry.durationMs = Math.round(performance.now() - started);
        entry.error = describe(error);
        throw error;
      }
    };
  }

  /** Records `fetch`, console errors and warnings, and uncaught errors of a window. */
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

/** The recorded calls as a HAR 1.2 log. Without `bodies`, it says only how long each body was. */
export function toHar(
  entries: readonly NetworkEntry[],
  bodies: boolean,
  origin: string,
  version: string,
): object {
  return {
    log: {
      version: "1.2",
      creator: { name: "SeeBand Web feedback", version },
      comment: bodies
        ? "Recorded by the app, not the browser: its last calls to /api, bodies cut at 50000 characters."
        : "Recorded by the app, not the browser: its last calls to /api, without bodies.",
      entries: entries.map((entry) => ({
        startedDateTime: entry.startedAt,
        time: entry.durationMs ?? 0,
        request: {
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
        },
        response: {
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
        },
        cache: {},
        timings: { send: 0, wait: entry.durationMs ?? 0, receive: 0 },
      })),
    },
  };
}

export function consoleText(entries: readonly ConsoleEntry[]): string {
  return entries
    .map((entry) => `${entry.time} [${entry.level}] ${entry.message}`)
    .join("\n");
}
