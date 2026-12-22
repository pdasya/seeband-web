import type { components, Schema } from "@seeband/api-client";

import type { ApiClient } from "./client";
import {
  ApiError,
  fetchOrThrow,
  NETWORK_ERROR,
  STREAM_ENDED,
  toApiError,
  UNEXPECTED_RESPONSE,
} from "./errors";

type Schemas = components["schemas"];

/** The generated type of the stream itself is `unknown`, so this names its four events. */
export type FitEvent =
  | Schemas["FitStarted"]
  | Schemas["FitIteration"]
  | Schemas["FitDone"]
  | Schemas["FitError"];

// Far above any event of the API. Past this, something else is answering, and the tab must not
// grow without limit.
const MAX_EVENT_CHARACTERS = 1_000_000;

const tooLong = (): ApiError =>
  new ApiError(200, UNEXPECTED_RESPONSE, "An event is too long");

interface EventParserState {
  line: string;
  data: string[];
  dataCharacters: number;
  // A CR may be half of a CRLF cut between chunks.
  skipLineFeed: boolean;
}

// Other lines do not matter here, and those from `:` keep the connection open.
const keepData = (state: EventParserState, line: string): void => {
  if (line !== "data" && !line.startsWith("data:")) {
    return;
  }
  const value = line.slice("data:".length).replace(/^ /, "");
  state.data.push(value);
  state.dataCharacters += value.length;

  if (state.dataCharacters > MAX_EVENT_CHARACTERS) {
    throw tooLong();
  }
};

const endLine = (state: EventParserState): string | null => {
  const { line } = state;
  state.line = "";

  if (line !== "") {
    keepData(state, line);

    return null;
  }

  if (state.data.length === 0) {
    return null;
  }
  const data = state.data.join("\n");
  state.data = [];
  state.dataCharacters = 0;

  return data;
};

const feed = (state: EventParserState, text: string): string[] => {
  const finished: string[] = [];
  let start = 0;

  if (state.skipLineFeed && text.length > 0) {
    state.skipLineFeed = false;

    if (text.startsWith("\n")) {
      start = 1;
    }
  }
  const lineEnd = /\r\n?|\n/g;
  lineEnd.lastIndex = start;
  for (
    let match = lineEnd.exec(text);
    match !== null;
    match = lineEnd.exec(text)
  ) {
    state.line += text.slice(start, match.index);
    start = match.index + match[0].length;
    state.skipLineFeed = match[0] === "\r" && start === text.length;
    const data = endLine(state);

    if (data !== null) {
      finished.push(data);
    }
  }
  state.line += text.slice(start);

  if (state.line.length + state.dataCharacters > MAX_EVENT_CHARACTERS) {
    throw tooLong();
  }

  return finished;
};

/** Turns chunks of a text/event-stream into the data of each finished event. */
const createEventParser = (): { feed: (text: string) => string[] } => {
  const state: EventParserState = {
    line: "",
    data: [],
    dataCharacters: 0,
    skipLineFeed: false,
  };

  return { feed: (text) => feed(state, text) };
};

export async function* readEventData(
  body: ReadableStream<Uint8Array>,
): AsyncGenerator<string, void, undefined> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  const parser = createEventParser();
  try {
    for (;;) {
      const { done, value } = await reader.read();

      if (done) {
        return;
      }
      yield* parser.feed(decoder.decode(value, { stream: true }));
    }
  } finally {
    await reader.cancel().catch(() => undefined);
  }
}

const parseEvent = <E extends { type: string }>(data: string): E => {
  let event: unknown;
  try {
    event = JSON.parse(data);
  } catch {
    throw new ApiError(200, UNEXPECTED_RESPONSE, "An event is not valid JSON");
  }

  if (
    typeof event !== "object" ||
    event === null ||
    typeof (event as { type?: unknown }).type !== "string"
  ) {
    throw new ApiError(200, UNEXPECTED_RESPONSE, "An event has no type");
  }

  return event as E;
};

/** A failure to read is a lost connection, unless it is a stop or already says what it is. */
const readNext = async (
  events: AsyncGenerator<string, void, undefined>,
  signal: AbortSignal | undefined,
): Promise<IteratorResult<string, void>> => {
  try {
    return await events.next();
  } catch (error) {
    if (signal?.aborted || error instanceof ApiError) {
      throw error;
    }
    throw new ApiError(
      0,
      NETWORK_ERROR,
      "The connection was lost during the fit",
    );
  }
};

/**
 * Aborting `signal` stops the fit on the server. No last event means a lost connection, not a Stop.
 */
export const streamFit = (
  client: Pick<ApiClient, "baseUrl" | "fetch">,
  request: Schema<"FitApiRequest">,
  signal?: AbortSignal,
): AsyncGenerator<FitEvent, void, undefined> =>
  streamEvents<FitEvent>(client, "/api/fit", request, signal);

async function* streamEvents<E extends { type: string }>(
  client: Pick<ApiClient, "baseUrl" | "fetch">,
  path: string,
  body: unknown,
  signal?: AbortSignal,
): AsyncGenerator<E, void, undefined> {
  const response = await fetchOrThrow(
    client.fetch,
    `${client.baseUrl}${path}`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream, application/json",
      },
      body: JSON.stringify(body),
      ...(signal === undefined ? {} : { signal }),
    },
  );

  if (!response.ok) {
    throw await toApiError(response);
  }

  if (response.body === null) {
    throw new ApiError(
      response.status,
      UNEXPECTED_RESPONSE,
      "The response has no body",
    );
  }
  const events = readEventData(response.body);
  try {
    for (;;) {
      const next = await readNext(events, signal);

      if (next.done) {
        break;
      }
      const event = parseEvent<E>(next.value);
      yield event;

      if (event.type === "done" || event.type === "error") {
        return;
      }
    }
  } finally {
    await events.return();
  }
  throw new ApiError(
    response.status,
    STREAM_ENDED,
    "The stream ended with no last event",
  );
}
