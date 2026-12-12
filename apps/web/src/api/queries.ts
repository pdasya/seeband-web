import { withEnergyBounds } from "@/model/parameters";
import { isComposition } from "@/model/composition";
import { useSessionStore } from "@/session/store";
import { QueryClient, queryOptions, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import {
  apiClient,
  type DpbParameterDomainQuery,
  type ModelsResponse,
} from "@/api/client";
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

/**
 * Historical density sessions retain their own metadata and parameter meanings. Three bands are
 * listed only with `band_composition_v1`, so their list is asked for too and joins the end of the
 * other. A selection of three bands has the models only once both lists have answered, so it
 * never meets a list without them. If only that list fails, the others stay offered, and a session that
 * chose three bands reports the failure.
 */
export function useModels() {
  const parameterization = useSessionStore(
    (state) => state.selection.parameterization ?? "explicit_fermi_v1",
  );
  const threeBand = useSessionStore((state) => isComposition(state.selection));
  const listed = useQuery({
    ...modelsQuery,
    queryKey: ["models", parameterization],
    queryFn: ({ signal }) => apiClient.getModels(signal, parameterization),
  });
  const composition = useQuery(compositionModelsQuery);
  // Only a selection of three bands waits for their list; the others add it when it comes.
  const settled = !threeBand || !composition.isPending;
  const failed = threeBand && composition.isError;
  const data = useMemo(
    () =>
      settled && !failed
        ? withEnergyDefaults(joinModels(listed.data, composition.data))
        : undefined,
    [settled, failed, listed.data, composition.data],
  );
  return {
    data,
    isPending: listed.isPending || (!failed && !settled),
    isError: listed.isError || failed,
  };
}

export const compositionModelsQuery = queryOptions({
  queryKey: ["models", "band_composition_v1"],
  queryFn: ({ signal }) => apiClient.getModels(signal, "band_composition_v1"),
});

/** The models of the first list, then those of the second it does not have. */
/** The descriptions with ±3 eV as the default bounds of E_F and the band offsets. */
export function withEnergyDefaults(
  response: ModelsResponse | undefined,
): ModelsResponse | undefined {
  if (response === undefined) return undefined;
  return {
    ...response,
    // A partial description, as a test's, passes as it is.
    models: response.models.map((model) => {
      const modes: unknown = model.fit_modes;
      if (!Array.isArray(modes)) return model;
      return {
        ...model,
        fit_modes: model.fit_modes.map((mode) => ({
          ...mode,
          parameters: mode.parameters.map(withEnergyBounds),
          ...(mode.parameter_overrides == null
            ? {}
            : {
                parameter_overrides: Object.fromEntries(
                  Object.entries(mode.parameter_overrides).map(
                    ([scattering, list]) => [
                      scattering,
                      list.map(withEnergyBounds),
                    ],
                  ),
                ),
              }),
        })),
      };
    }),
  };
}

export function joinModels(
  listed: ModelsResponse | undefined,
  more: ModelsResponse | undefined,
): ModelsResponse | undefined {
  if (listed === undefined || more === undefined) return listed;
  const known = new Set(listed.models.map(({ id }) => id));
  const added = more.models.filter(({ id }) => !known.has(id));
  return added.length === 0
    ? listed
    : { ...listed, models: [...listed.models, ...added] };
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
