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

export interface ReportFile {
  name: string;
  bytes: Uint8Array;
}

const encoder = new TextEncoder();

function json(value: object): Uint8Array {
  return encoder.encode(`${JSON.stringify(value, null, 2)}\n`);
}

/** The files every report sends besides the user's own: the app's state, a HAR file with bodies, and the console. */
export function generatedFiles(
  state: object,
  network: readonly NetworkEntry[],
  consoleEntries: readonly ConsoleEntry[],
  origin: string,
  version: string,
): ReportFile[] {
  return [
    { name: "app-state.json", bytes: json(state) },
    { name: "network.har", bytes: json(toHar(network, true, origin, version)) },
    {
      name: "console.log",
      bytes: encoder.encode(`${consoleText(consoleEntries)}\n`),
    },
  ];
}

export type LimitProblem =
  | { kind: "too_many" }
  | { kind: "too_large"; name: string }
  | { kind: "too_large_total" };

export function limitProblem(
  files: readonly ReportFile[],
): LimitProblem | null {
  if (files.length > MAX_FILES) {
    return { kind: "too_many" };
  }
  const large = files.find((file) => file.bytes.length > MAX_FILE_BYTES);
  if (large !== undefined) {
    return { kind: "too_large", name: large.name };
  }
  const total = files.reduce((sum, file) => sum + file.bytes.length, 0);
  return total > MAX_TOTAL_BYTES ? { kind: "too_large_total" } : null;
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
