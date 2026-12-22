import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import { isComposition } from "@entities/fit-model/@x/session";
import {
  apiClient,
  compositionModelsQuery,
  joinModels,
  modelsQuery,
  type Schema,
  unwrap,
} from "@shared/api";

import { useSessionStore } from "../model/store";

/**
 * Three bands are listed only with `band_composition_v1`, so that list is asked too; a three-band
 * selection waits for both, and if only it fails the other models stay.
 */
export const useModels = () => {
  const parameterization = useSessionStore(
    (state) => state.selection.parameterization ?? "explicit_fermi_v1",
  );
  const threeBand = useSessionStore((state) => isComposition(state.selection));
  const listed = useQuery({
    ...modelsQuery,
    queryKey: ["models", parameterization],
    queryFn: ({ signal }) =>
      unwrap(
        apiClient.GET("/api/models", {
          params: { query: { parameterization } },
          signal,
        }),
      ),
  });
  const composition = useQuery(compositionModelsQuery);
  const settled = !threeBand || !composition.isPending;
  const failed = threeBand && composition.isError;
  const data = useMemo(
    () =>
      settled && !failed
        ? joinModels(listed.data, composition.data)
        : undefined,
    [settled, failed, listed.data, composition.data],
  );

  return {
    data,
    isPending: listed.isPending || (!failed && !settled),
    isError: listed.isError || failed,
  };
};

/** The chosen model's modes, which a change of a parameter reaches where they take it. */
export const useModelModes = ():
  readonly Schema<"FitModeResponse">[] | undefined => {
  const { data } = useModels();
  const model = useSessionStore((state) => state.selection.model);

  return data?.models.find(({ id }) => id === model)?.fit_modes;
};
