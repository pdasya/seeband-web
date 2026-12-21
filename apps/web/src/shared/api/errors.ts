import type { components } from "@seeband/api-client";

type ErrorBody = components["schemas"]["ErrorResponse"];
export type ApiErrorDetail = components["schemas"]["ErrorDetail"];

export const NETWORK_ERROR = "network_error";
export const UNEXPECTED_RESPONSE = "unexpected_response";
export const STREAM_ENDED = "stream_ended";

/** Show `code` through i18n. `message` is English text for developers. */
export class ApiError extends Error {
  // eslint-disable-next-line max-params -- the error's fields, passed positionally across the app and its tests
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: ApiErrorDetail[] = [],
    readonly retryAfterS: number | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const isErrorBody = (body: unknown): body is ErrorBody => {
  if (typeof body !== "object" || body === null) {
    return false;
  }
  const { code, message, details } = body as Partial<ErrorBody>;

  return (
    typeof code === "string" &&
    typeof message === "string" &&
    Array.isArray(details)
  );
};

const retryAfterS = (response: Response): number | null => {
  // The other form is a date, which the API does not send.
  const header = response.headers.get("retry-after");

  return header !== null && /^\d+$/.test(header) ? Number(header) : null;
};

/** Not every error response is in the API's format, as when a proxy answers. */
export const toApiError = async (response: Response): Promise<ApiError> => {
  let body: unknown;
  try {
    body = await response.json();
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") {
      throw error;
    }
    body = undefined;
  }

  if (isErrorBody(body)) {
    return new ApiError(
      response.status,
      body.code,
      body.message,
      body.details,
      retryAfterS(response),
    );
  }

  return new ApiError(
    response.status,
    UNEXPECTED_RESPONSE,
    "The response is not in the API's format",
  );
};

export const fetchOrThrow = async (
  fetchFunction: typeof fetch,
  url: string,
  init: RequestInit,
): Promise<Response> => {
  try {
    return await fetchFunction(url, init);
  } catch (error) {
    if (init.signal?.aborted) {
      throw error;
    }
    throw new ApiError(0, NETWORK_ERROR, "The server could not be reached");
  }
};
