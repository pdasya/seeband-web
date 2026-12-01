import { useSessionStore } from "@/session/store";
import { QueryClient, queryOptions, useQuery } from "@tanstack/react-query";

import { apiClient, type DpbParameterDomainQuery } from "@/api/client";
import { ApiError, NETWORK_ERROR } from "@/api/errors";

const MAX_RETRIES = 1;

/** Only what can pass by itself. A 429 says when to try again, and FS tasks show that. */
export function canRetry(failures: number, error: unknown): boolean {
  if (failures >= MAX_RETRIES || !(error instanceof ApiError)) {
    return false;
  }
  return error.code === NETWORK_ERROR || error.status === 503;
}

/** Answers stay in memory only, as measurements must not be stored. */
export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: canRetry, refetchOnWindowFocus: false },
      mutations: { retry: false },
    },
  });
}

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

/** Historical density sessions retain their own metadata and parameter meanings. */
export function useModels() {
  const parameterization = useSessionStore(
    (state) => state.selection.parameterization ?? "explicit_fermi_v1",
  );
  return useQuery({
    ...modelsQuery,
    queryKey: ["models", parameterization],
    queryFn: ({ signal }) => apiClient.getModels(signal, parameterization),
  });
}

/** The admissible interval of one explicit DPB control at the other current values, or none. */
export function useDpbParameterDomain(query: DpbParameterDomainQuery | null) {
  return useQuery({
    queryKey: ["dpb-parameter-domain", query],
    queryFn: ({ signal }) =>
      apiClient.getDpbParameterDomain(query as DpbParameterDomainQuery, signal),
    enabled: query !== null,
    // The last interval of the same bands stays while the next is on its way, so the note
    // does not flicker. Another configuration starts with no note.
    placeholderData: (previous, previousQuery) =>
      (previousQuery?.queryKey[1] as DpbParameterDomainQuery | null | undefined)
        ?.band_configuration === query?.band_configuration
        ? previous
        : undefined,
    staleTime: Infinity,
  });
}
