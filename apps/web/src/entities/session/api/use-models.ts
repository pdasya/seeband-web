import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import { isComposition, NEW_DPB } from "@entities/fit-model/@x/session";
import {
  apiClient,
  compositionModelsQuery,
  FILLING,
  joinModels,
  modelsQuery,
  type Schema,
  unwrap,
} from "@shared/api";

import { type SessionState, useSessionStore } from "../model/store";

type ListedBy = Pick<SessionState["selection"], "model" | "parameterization">;

/**
 * Three bands are listed only with `band_composition_v1`, so that list is asked too; a three-band
 * selection waits for both, and if only it fails the other models stay.
 */
export const useModels = () =>
  useModelsOf(useSessionStore((state) => state.selection));

/** The descriptions a selection was made with, which an earlier fit may not share with the session. */
export const useModelsOf = (selection: ListedBy) => {
  const parameterization = selection.parameterization ?? NEW_DPB;
  const threeBand = isComposition(selection);
  const listed = useQuery({
    ...modelsQuery,
    queryKey: ["models", parameterization],
    queryFn: ({ signal }) =>
      unwrap(
        apiClient.GET("/api/models", {
          params: { query: { parameterization, filling: FILLING } },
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
