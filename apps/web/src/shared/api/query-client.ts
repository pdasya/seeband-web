import { QueryClient, queryOptions } from "@tanstack/react-query";

import { apiClient, type ModelsResponse } from "./client";
import { ApiError, NETWORK_ERROR } from "./errors";

const MAX_RETRIES = 1;

/** Only what can pass by itself. A 429 says when to try again, and FS tasks show that. */
export const canRetry = (failures: number, error: unknown): boolean => {
  if (failures >= MAX_RETRIES || !(error instanceof ApiError)) {
    return false;
  }

  return error.code === NETWORK_ERROR || error.status === 503;
};

/** Answers stay in memory only, as measurements must not be stored. */
export const createQueryClient = (): QueryClient =>
  new QueryClient({
    defaultOptions: {
      queries: { retry: canRetry, refetchOnWindowFocus: false },
      mutations: { retry: false },
    },
  });

export const modelsQuery = queryOptions({
  queryKey: ["models", "explicit_fermi_v1"],
  queryFn: ({ signal }) => apiClient.getModels(signal, "explicit_fermi_v1"),
});

export const demoQuery = queryOptions({
  queryKey: ["demo"],
  queryFn: ({ signal }) => apiClient.getDemo(signal),
  // It changes only with a new release.
  staleTime: Infinity,
});

export const compositionModelsQuery = queryOptions({
  queryKey: ["models", "band_composition_v1"],
  queryFn: ({ signal }) => apiClient.getModels(signal, "band_composition_v1"),
});

export const joinModels = (
  listed: ModelsResponse | undefined,
  more: ModelsResponse | undefined,
): ModelsResponse | undefined => {
  if (listed === undefined || more === undefined) return listed;
  const known = new Set(listed.models.map(({ id }) => id));
  const added = more.models.filter(({ id }) => !known.has(id));

  return added.length === 0
    ? listed
    : { ...listed, models: [...listed.models, ...added] };
};
