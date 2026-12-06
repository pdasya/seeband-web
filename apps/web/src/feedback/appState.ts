import { QUANTITIES, type SessionState } from "@/session/store";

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
