import type { components, operations } from "@seeband/api-client";

import {
  ApiError,
  fetchOrThrow,
  toApiError,
  UNEXPECTED_RESPONSE,
} from "@/api/errors";

type Schemas = components["schemas"];

export type HealthResponse = Schemas["HealthResponse"];
export type ModelsResponse =
  operations["get_models"]["responses"][200]["content"]["application/json"];
export type CalcRequest = Schemas["CalcRequest"];
export type CalcResponse = Schemas["CalcResponse"];
export type BandDiagramRequest = Schemas["BandDiagramRequest"];
export type DopingSweepRequest = Schemas["DopingSweepRequest"];
export type DopingSweepResponse = Schemas["DopingSweepResponse"];
export type BandDiagramResponse = Schemas["BandDiagramResponse"];
export type ParseRequest = Schemas["ParseRequest"];
export type ParseResponse = Schemas["ParseResponse"];
export type GuessRequest = Schemas["GuessRequest"];
export type GuessResponse =
  operations["post_guess"]["responses"][200]["content"]["application/json"];
export type DemoResponse = Schemas["DemoResponse"];
export type FitRequest = Schemas["FitApiRequest"];
export type StartRequest = Schemas["StartRequest"];
export type StartResponse = Schemas["StartResponse"];
export type FeedbackRequest = Schemas["FeedbackRequest"];
export type FeedbackResponse = Schemas["FeedbackResponse"];
export type DpbParameterDomainQuery =
  operations["get_dpb_parameter_domain"]["parameters"]["query"];
export type ParameterDomain = Schemas["ParameterDomain"];

export interface ApiClientOptions {
  /** Empty in the app, as `/api` is on its own origin. See the README. */
  baseUrl?: string;
  fetch?: typeof fetch;
}

/** The calls of the API. Each takes a signal, to stop it. */
export class ApiClient {
  readonly baseUrl: string;
  readonly fetch: typeof fetch;

  constructor({ baseUrl = "", fetch: fetchFunction }: ApiClientOptions = {}) {
    this.baseUrl = baseUrl;
    // Called through a function, as a browser's `fetch` must not get another `this`.
    this.fetch =
      fetchFunction ?? ((input, init) => globalThis.fetch(input, init));
  }

  getHealth(signal?: AbortSignal) {
    return this.request<HealthResponse>(
      "GET",
      "/api/health",
      undefined,
      signal,
    );
  }

  getModels(
    signal?: AbortSignal,
    parameterization?: NonNullable<
      operations["get_models"]["parameters"]["query"]
    >["parameterization"],
  ) {
    return this.request<ModelsResponse>(
      "GET",
      parameterization
        ? `/api/models?parameterization=${parameterization}`
        : "/api/models",
      undefined,
      signal,
    );
  }

  getDemo(signal?: AbortSignal) {
    return this.request<DemoResponse>("GET", "/api/demo", undefined, signal);
  }

  getDpbParameterDomain(query: DpbParameterDomainQuery, signal?: AbortSignal) {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== null) params.set(key, String(value));
    }
    return this.request<ParameterDomain>(
      "GET",
      `/api/dpb/parameter-domain?${params.toString()}`,
      undefined,
      signal,
    );
  }

  migrateDpb(body: Schemas["LegacyDpbPoint"], signal?: AbortSignal) {
    return this.request<Schemas["ConvertedDpbPoint"]>(
      "POST",
      "/api/dpb/migrate",
      body,
      signal,
    );
  }

  postCalc(body: CalcRequest, signal?: AbortSignal) {
    return this.request<CalcResponse>("POST", "/api/calc", body, signal);
  }

  postBandDiagram(body: BandDiagramRequest, signal?: AbortSignal) {
    return this.request<BandDiagramResponse>(
      "POST",
      "/api/band-diagram",
      body,
      signal,
    );
  }

  postDopingSweep(body: DopingSweepRequest, signal?: AbortSignal) {
    return this.request<DopingSweepResponse>(
      "POST",
      "/api/doping-sweep",
      body,
      signal,
    );
  }

  postParse(body: ParseRequest, signal?: AbortSignal) {
    return this.request<ParseResponse>("POST", "/api/parse", body, signal);
  }

  postGuess(body: GuessRequest, signal?: AbortSignal) {
    return this.request<GuessResponse>("POST", "/api/guess", body, signal);
  }

  postStart(body: StartRequest, signal?: AbortSignal) {
    return this.request<StartResponse>("POST", "/api/start", body, signal);
  }

  postFeedback(body: FeedbackRequest, signal?: AbortSignal) {
    return this.request<FeedbackResponse>(
      "POST",
      "/api/feedback",
      body,
      signal,
    );
  }

  private async request<T>(
    method: "GET" | "POST",
    path: string,
    body: unknown,
    signal: AbortSignal | undefined,
  ): Promise<T> {
    const response = await fetchOrThrow(this.fetch, `${this.baseUrl}${path}`, {
      method,
      ...(body === undefined
        ? {}
        : {
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          }),
      ...(signal === undefined ? {} : { signal }),
    });
    if (!response.ok) {
      throw await toApiError(response);
    }
    try {
      return (await response.json()) as T;
    } catch (error) {
      if (signal?.aborted) {
        throw error;
      }
      throw new ApiError(
        response.status,
        UNEXPECTED_RESPONSE,
        "The response is not valid JSON",
      );
    }
  }
}

export const apiClient = new ApiClient();
