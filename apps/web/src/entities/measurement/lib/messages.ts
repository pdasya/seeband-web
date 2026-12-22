import type { components } from "@seeband/api-client";

import { ApiError, NETWORK_ERROR } from "@shared/api";
import { FileReadError } from "@shared/lib/read-file";

import { MEASUREMENT_STRINGS } from "../config/strings";

type Issue = components["schemas"]["IssueResponse"];

const ABOUT_A_COLUMN: ReadonlySet<Issue["code"]> = new Set([
  "unit_differs",
  "unit_assumed",
  "unit_not_allowed",
  "implausible_magnitude",
  "repeated_header",
  "repeated_role",
  "resistivity_and_conductivity",
]);

const ONLY_INFORMATION: ReadonlySet<Issue["code"]> = new Set([
  "few_rows",
  "unsorted_temperature",
  "duplicate_temperature",
  "preamble_skipped",
]);

const QUANTITY_MISSING: ReadonlySet<Issue["code"]> = new Set([
  "expected_not_found",
  "no_quantity",
]);

const ABOUT_THE_MAPPING: ReadonlySet<Issue["code"]> = new Set([
  "missing_temperature",
  "repeated_role",
  "resistivity_and_conductivity",
  "unit_not_allowed",
]);

// A choice can mend these: a negative ρ or σ may be S with its sign, which is common.
const MENDED_BY_A_CHOICE: ReadonlySet<Issue["code"]> = new Set([
  ...ABOUT_THE_MAPPING,
  "negative_resistivity",
  "non_positive_conductivity",
]);

// These describe the file, whatever its columns hold, so they stay after a choice.
const ABOUT_THE_FILE: ReadonlySet<Issue["code"]> = new Set([
  "header_mismatch",
  "preamble_skipped",
]);

export const errorsAChoiceCanMend = (errors: readonly Issue[]): boolean =>
  errors.every(({ code }) => MENDED_BY_A_CHOICE.has(code));

export const fileWarnings = (warnings: readonly Issue[]): Issue[] =>
  warnings.filter(({ code }) => ABOUT_THE_FILE.has(code));

export const errorsAreAboutTheMapping = (errors: readonly Issue[]): boolean =>
  errors.every(({ code }) => ABOUT_THE_MAPPING.has(code));

export const explainingWarnings = (warnings: readonly Issue[]): Issue[] =>
  warnings.filter(
    ({ code }) => !ONLY_INFORMATION.has(code) && !QUANTITY_MISSING.has(code),
  );

export const issueMessage = (issue: Issue): string => {
  const { data } = MEASUREMENT_STRINGS;
  const text = data.issues[issue.code];

  if (issue.line !== undefined && issue.line !== null) {
    return `${data.line} ${String(issue.line)}: ${text}`;
  }

  if (
    ABOUT_A_COLUMN.has(issue.code) &&
    issue.column !== undefined &&
    issue.column !== null
  ) {
    return `${data.column} ${String(issue.column + 1)}: ${text}`;
  }

  return text;
};

const MAX_SHOWN_ERRORS = 3;

/** Errors if any; else the missing quantity and what may explain it, as other warnings distract. */
export const noDataMessages = (
  errors: readonly Issue[],
  warnings: readonly Issue[],
): string[] => {
  const { data } = MEASUREMENT_STRINGS;

  if (errors.length > 0) {
    const shown = errors.slice(0, MAX_SHOWN_ERRORS).map(issueMessage);
    const more = errors.length - shown.length;

    return more > 0 ? [...shown, `${data.andMore} ${String(more)}`] : shown;
  }
  const reasons = explainingWarnings(warnings);

  return [data.quantityNotFound, ...reasons.map(issueMessage)];
};

/** It never shows an error's own text. */
export const failureMessage = (error: unknown): string => {
  const { data } = MEASUREMENT_STRINGS;

  if (error instanceof FileReadError) {
    return data.fileProblems[error.problem];
  }

  if (!(error instanceof ApiError)) {
    return data.parseFailed;
  }

  return (
    apiFailureMessages().get(error.details[0]?.code ?? error.code) ??
    // This is the server's or a proxy's trouble, such as a 502, and the file may be fine.
    (error.status >= 500 ? data.serverUnavailable : data.parseFailed)
  );
};

const apiFailureMessages = (): ReadonlyMap<string, string> => {
  const { data } = MEASUREMENT_STRINGS;

  return new Map([
    ["invalid_interpolation_range", data.interpolation.invalidRange],
    ["too_many_rows", data.tooManyRows],
    ["request_too_large", data.fileProblems.file_too_large],
    ["string_too_long", data.fileProblems.file_too_large],
    ["rate_limited", data.rateLimited],
    ["calculation_busy", data.serverBusy],
    ["server_busy", data.serverBusy],
    ["client_calc_limit", data.serverBusy],
    ["request_timeout", data.uploadTooSlow],
    [NETWORK_ERROR, data.networkError],
  ]);
};
