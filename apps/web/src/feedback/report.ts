import type { FeedbackRequest } from "@/api/client";
import {
  consoleText,
  type ConsoleEntry,
  type NetworkEntry,
  toHar,
} from "@/feedback/recorder";
import { QUANTITIES, type SessionState } from "@/session/store";

/** The server's limits, checked here first so that a user hears before sending. */
export const MAX_FILES = 8;
export const MAX_FILE_BYTES = 4_000_000;
export const MAX_TOTAL_BYTES = 6_000_000;

export interface ReportFile {
  name: string;
  bytes: Uint8Array;
}

export interface ReportChoices {
  state: boolean;
  logs: boolean;
  bodies: boolean;
}

/** What the app's state says about a problem, without any measured or fitted value. */
export function appState(
  session: Pick<SessionState, "selection" | "fit" | "data">,
  page: string,
  version: string,
): object {
  const { selection, fit, data } = session;
  return {
    page,
    app_version: version,
    model: selection.model,
    fit_mode: selection.fitMode,
    scattering: selection.scattering,
    parameterization: selection.parameterization ?? null,
    bands: selection.bands ?? null,
    band_configuration: selection.bandConfiguration ?? null,
    degeneracy: [selection.band1Degeneracy, selection.band2Degeneracy],
    fit_range_k: [selection.minTemperatureK, selection.maxTemperatureK],
    fit_status: fit.status,
    ...(fit.status === "failed" ? { fit_error: fit.failure.code } : {}),
    ...(fit.status === "done"
      ? {
          fit_termination: fit.result.status,
          fit_algorithm: fit.result.algorithm ?? null,
        }
      : {}),
    loaded: Object.fromEntries(
      QUANTITIES.flatMap((quantity) => {
        const loaded = data[quantity];
        return loaded === undefined
          ? []
          : [
              [
                quantity,
                {
                  loaded_as: loaded.measurement.loaded_as,
                  points: loaded.measurement.points,
                  source: loaded.source.kind,
                },
              ],
            ];
      }),
    ),
  };
}

const encoder = new TextEncoder();

function json(value: object): Uint8Array {
  return encoder.encode(`${JSON.stringify(value, null, 2)}\n`);
}

/** The files a report sends besides the user's own, as the ticks choose. */
export function generatedFiles(
  choices: ReportChoices,
  state: object,
  network: readonly NetworkEntry[],
  consoleEntries: readonly ConsoleEntry[],
  origin: string,
  version: string,
): ReportFile[] {
  const files: ReportFile[] = [];
  if (choices.state) {
    files.push({ name: "app-state.json", bytes: json(state) });
  }
  if (choices.logs) {
    files.push({
      name: "network.har",
      bytes: json(toHar(network, choices.bodies, origin, version)),
    });
    files.push({
      name: "console.log",
      bytes: encoder.encode(`${consoleText(consoleEntries)}\n`),
    });
  }
  return files;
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
  fields: Pick<FeedbackRequest, "kind" | "title" | "description"> & {
    email: string;
  },
  files: readonly ReportFile[],
  page: string,
  version: string,
): FeedbackRequest {
  const email = fields.email.trim();
  return {
    kind: fields.kind,
    title: fields.title.trim(),
    description: fields.description.trim(),
    ...(email === "" ? {} : { email }),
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
