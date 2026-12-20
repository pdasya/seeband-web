import type { paths } from "@seeband/api-client";
import createClient, { type Client, type Middleware } from "openapi-fetch";

import {
  ApiError,
  NETWORK_ERROR,
  toApiError,
  UNEXPECTED_RESPONSE,
} from "./errors";

interface ApiClientOptions {
  /** Empty in the app, as `/api` is on its own origin. See the README. */
  baseUrl?: string;
  fetch?: typeof fetch;
}

/** The typed client of openapi-fetch, with what `streamFit` needs to call the API itself. */
export type ApiClient = Client<paths> & Required<ApiClientOptions>;

/** Every failure becomes an `ApiError`, except a stop, which stays what it was. */
const errors: Middleware = {
  onError: ({ request }) =>
    request.signal.aborted
      ? undefined
      : new ApiError(0, NETWORK_ERROR, "The server could not be reached"),
  onResponse: async ({ response }) => {
    if (!response.ok) {
      throw await toApiError(response);
    }

    return undefined;
  },
};

export const createApiClient = ({
  baseUrl = "",
  fetch: fetchFunction,
}: ApiClientOptions = {}): ApiClient => {
  // Called through a function, as a browser's `fetch` must not get another `this`.
  const fetch: typeof globalThis.fetch =
    fetchFunction ?? ((input, init) => globalThis.fetch(input, init));
  const client = createClient<paths>({ baseUrl, fetch });
  client.use(errors);

  return Object.assign(client, { baseUrl, fetch });
};

export const apiClient = createApiClient();

/**
 * The data of a call, such as `await unwrap(apiClient.GET("/api/health"))`. The middleware has
 * thrown any failure already; here a success whose body is empty or not JSON is one too.
 */
export const unwrap = async <Data>(
  call: Promise<{ data?: Data; response: Response }>,
): Promise<Data> => {
  let data: Data | undefined;
  try {
    ({ data } = await call);
  } catch (error) {
    // openapi-fetch parses the body itself, and a stop while it reads stays a stop.
    if (!(error instanceof SyntaxError)) {
      throw error;
    }
    data = undefined;
  }

  if (data === undefined) {
    throw new ApiError(
      200,
      UNEXPECTED_RESPONSE,
      "The response is not valid JSON",
    );
  }

  return data;
};
