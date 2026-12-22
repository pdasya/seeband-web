import { carrierValidationMessage } from "@entities/fit-model";
import { SESSION_STRINGS } from "@entities/session";
import { type ApiError, NETWORK_ERROR } from "@shared/api";
import { retriesByItself } from "@shared/lib/latest-only";

const { chart: text } = SESSION_STRINGS;

const calculationFailedText = (error: ApiError): string => {
  const messages: Record<string, string> = text.calculationDetails;
  const detail = error.details.find(({ code }) =>
    Object.hasOwn(messages, code),
  );

  return messages[detail?.code ?? ""] ?? text.noResult;
};

// The server is busy, with the calculations of others or of this page, and says when to retry.
const busyText = (error: ApiError): string =>
  retriesByItself(error) ? text.busy : text.serverUnavailable;

const FAILURE_TEXTS: Record<string, (error: ApiError) => string> = {
  validation_error: (error) =>
    carrierValidationMessage(error.details) ?? text.calcFailed,
  calculation_failed: calculationFailedText,
  rate_limited: (error) =>
    retriesByItself(error) ? text.rateLimited : text.rateLimitedWait,
  calculation_busy: busyText,
  server_busy: busyText,
  client_calc_limit: busyText,
  [NETWORK_ERROR]: () => text.networkError,
};

const otherFailureText = (error: ApiError): string =>
  error.status >= 500 ? text.serverUnavailable : text.calcFailed;

export const failureText = (error: ApiError): string => {
  const byCode = Object.hasOwn(FAILURE_TEXTS, error.code)
    ? FAILURE_TEXTS[error.code]
    : undefined;

  return (byCode ?? otherFailureText)(error);
};
