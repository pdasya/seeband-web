import type { FeedbackRequest } from "@/api/client";
import {
  consoleText,
  type ConsoleEntry,
  type NetworkEntry,
  toHar,
} from "@/feedback/recorder";

/** The server's limits, checked here first so that a user hears before sending. */
export const MAX_FILES = 8;
export const MAX_FILE_BYTES = 4_000_000;
export const MAX_TOTAL_BYTES = 6_000_000;
/** The files every report adds, and the room kept for them, so that the user's files never crowd them out. */
const GENERATED_FILES = 3;
const GENERATED_RESERVE_BYTES = 500_000;
export const MAX_USER_FILES = MAX_FILES - GENERATED_FILES;
export const MAX_USER_TOTAL_BYTES = MAX_TOTAL_BYTES - GENERATED_RESERVE_BYTES;
/** What the server takes, as it publishes each file: data, logs and pictures. */
export const ALLOWED_EXTENSIONS = new Set([
  "txt",
  "csv",
  "tsv",
  "dat",
  "asc",
  "json",
  "har",
  "log",
  "md",
  "png",
  "jpg",
  "jpeg",
  "gif",
  "webp",
  "pdf",
]);

/** Whether the server takes a file of this name. One with no extension must be text, which it checks. */
export function allowedName(name: string): boolean {
  const dot = name.lastIndexOf(".");
  return dot <= 0 || ALLOWED_EXTENSIONS.has(name.slice(dot + 1).toLowerCase());
}

export interface ReportFile {
  name: string;
  bytes: Uint8Array;
}

const encoder = new TextEncoder();

function json(value: object): Uint8Array {
  return encoder.encode(`${JSON.stringify(value, null, 2)}\n`);
}

/**
 * The HAR file within `budget` bytes: whole if it fits, else without the bodies of the oldest
 * calls, then without the oldest calls, and saying so in its comment.
 */
export function fittedHar(
  network: readonly NetworkEntry[],
  budget: number,
  origin: string,
  version: string,
): Uint8Array {
  let entries = [...network];
  let stripped = 0;
  let dropped = 0;
  for (;;) {
    const har = toHar(entries, true, origin, version) as {
      log: { comment: string };
    };
    if (stripped > 0 || dropped > 0) {
      har.log.comment += ` To fit the report's size, ${String(stripped)} of the oldest calls lost their bodies and ${String(dropped)} were left out.`;
    }
    const bytes = json(har);
    if (bytes.length <= budget || entries.length === 0) {
      return bytes;
    }
    const withBody = entries.findIndex(
      (entry) => entry.requestBody !== null || entry.responseBody !== null,
    );
    if (withBody >= 0) {
      const entry = entries[withBody];
      if (entry !== undefined) {
        entries[withBody] = { ...entry, requestBody: null, responseBody: null };
        stripped += 1;
      }
    } else {
      entries = entries.slice(1);
      dropped += 1;
    }
  }
}

/**
 * The files every report sends besides the user's own: the app's state, a HAR file with bodies,
 * and the console. Built when the report is sent, so that they hold what happened until then. The
 * HAR file takes the room the user's files and the others leave.
 */
export function generatedFiles(
  state: object,
  network: readonly NetworkEntry[],
  consoleEntries: readonly ConsoleEntry[],
  origin: string,
  version: string,
  userBytes = 0,
): ReportFile[] {
  const stateFile = { name: "app-state.json", bytes: json(state) };
  const consoleFile = {
    name: "console.log",
    bytes: encoder.encode(`${consoleText(consoleEntries)}\n`),
  };
  const room = Math.min(
    MAX_FILE_BYTES,
    MAX_TOTAL_BYTES -
      userBytes -
      stateFile.bytes.length -
      consoleFile.bytes.length,
  );
  return [
    stateFile,
    {
      name: "network.har",
      bytes: fittedHar(network, Math.max(0, room), origin, version),
    },
    consoleFile,
  ];
}

export type LimitProblem =
  | { kind: "too_many" }
  | { kind: "too_large"; name: string }
  | { kind: "too_large_total" };

/** Whether the user's files fit beside the generated ones. */
export function limitProblem(
  files: readonly ReportFile[],
): LimitProblem | null {
  if (files.length > MAX_USER_FILES) {
    return { kind: "too_many" };
  }
  const large = files.find((file) => file.bytes.length > MAX_FILE_BYTES);
  if (large !== undefined) {
    return { kind: "too_large", name: large.name };
  }
  return totalBytes(files) > MAX_USER_TOTAL_BYTES
    ? { kind: "too_large_total" }
    : null;
}

export function totalBytes(files: readonly ReportFile[]): number {
  return files.reduce((sum, file) => sum + file.bytes.length, 0);
}

export function toBase64(bytes: Uint8Array): string {
  let binary = "";
  const chunk = 0x8000;
  for (let start = 0; start < bytes.length; start += chunk) {
    binary += String.fromCharCode(...bytes.subarray(start, start + chunk));
  }
  return btoa(binary);
}

export function feedbackRequest(
  fields: Pick<FeedbackRequest, "kind" | "title" | "description" | "email">,
  files: readonly ReportFile[],
  page: string,
  version: string,
): FeedbackRequest {
  return {
    kind: fields.kind,
    title: fields.title.trim(),
    description: fields.description.trim(),
    email: fields.email.trim(),
    page,
    app_version: version,
    attachments: files.map((file) => ({
      name: file.name,
      content_base64: toBase64(file.bytes),
    })),
  };
}

export function formatBytes(bytes: number): string {
  if (bytes < 1000) {
    return `${String(bytes)} B`;
  }
  if (bytes < 1_000_000) {
    return `${(bytes / 1000).toFixed(1)} kB`;
  }
  return `${(bytes / 1_000_000).toFixed(1)} MB`;
}
