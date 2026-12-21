import type { components } from "@seeband/api-client";

import { parameterValues } from "@entities/fit-model/@x/session";
import type { Schema } from "@shared/api";

import { archivedDpbControls } from "./carry";
import {
  currentSelection,
  historicalIonizedControls,
  type SessionContent,
  type SessionFile,
} from "./session-file";

export type HallMassConvention = "single_valley" | "all_valley";

/** Keep final fit energies and final mass together; defaults only fill fixed inputs. */
export const legacyVector = (
  content: SessionContent,
  description?: Schema<"FitModeResponse">,
): Record<string, number> => {
  const mode = content.selection.fitMode ?? "dpb_s_rho";
  const defaults = description ? parameterValues(description, undefined) : {};
  const drafts = {
    ...content.guessedParameters?.[mode],
    ...content.parameters[mode],
  };

  if (content.fit === null) return { ...defaults, ...drafts };

  return Object.fromEntries(
    Object.entries({
      ...defaults,
      ...archivedControlsOf(drafts),
      ...content.fit.request?.start,
      ...content.fit.result.parameters,
    }).filter((entry): entry is [string, number] => entry[1] !== null),
  );
};

type ConvertedPoint = components["schemas"]["ConvertedDpbPoint"];

const restoresStructuralB = (content: SessionContent, mode: string): boolean =>
  mode === "dpb_s" &&
  (content.selection.scattering === "ionized" ||
    (content.ionizedBInputs !== true &&
      content.selection.scattering !== "acPhDis"));

const legacyHallSource = (
  content: SessionContent,
  point: ConvertedPoint,
  [band1, band2]: readonly [number, number],
  hallMassConvention: HallMassConvention | undefined,
) =>
  hallMassConvention && {
    hallMassConvention,
    sourceValleyCount:
      content.fit?.request?.band_1_degeneracy ??
      content.selection.band1Degeneracy,
    singleValleyMass: point.parameters.m1,
    band1Degeneracy: band1,
    band2Degeneracy: band2,
  };

const convertedHeld = (
  held: SessionContent["held"],
): SessionContent["held"] => ({
  ...withoutLegacyDpb(held),
  ...Object.fromEntries(
    Object.entries(held)
      .filter(
        ([mode, names]) =>
          mode.startsWith("dpb_") &&
          names.some((name) => archivedDpbControls.has(name)),
      )
      .map(([mode, names]) => [
        mode,
        names.filter((name) => archivedDpbControls.has(name)),
      ]),
  ),
});

/* eslint-disable max-params -- public signature, called positionally by the session opener and tests */
export const convertedSession = (
  session: SessionFile,
  point: ConvertedPoint,
  band1: number,
  band2: number,
  fermiEnergyK: number,
  hallMassConvention?: HallMassConvention,
): SessionContent => {
  const content = session.content;
  const mode = content.selection.fitMode ?? "dpb_s_rho";
  const restoreStructuralB = restoresStructuralB(content, mode);
  const controls = historicalIonizedControls(content, true);
  // These transport controls keep their units when the band representation changes.
  const parameters = legacyControls(controls.parameters);
  const selection = currentSelection(content.selection);
  delete selection.netElectronDensityPerM3;
  delete selection.carrierType;

  return {
    ionizedBInputs: true,
    ...content,
    selection: {
      ...selection,
      parameterization: "explicit_fermi_v1",
      bandConfiguration: point.band_configuration,
      band1Degeneracy: band1,
      band2Degeneracy: band2,
      fitAbsoluteMass: undefined,
      legacySource: historicalSource(
        session,
        legacyHallSource(content, point, [band1, band2], hallMassConvention),
      ),
    },
    parameters: {
      ...withoutLegacyDpb(content.parameters),
      ...parameters,
      [mode]: {
        ...parameters[mode],
        ...point.parameters,
        fermi_energy: fermiEnergyK,
        ...(restoreStructuralB ? { B: controls.parameters.dpb_s?.B ?? 1 } : {}),
      },
    },
    guessedParameters: withoutLegacyDpb(content.guessedParameters ?? {}),
    customBounds: {
      ...withoutLegacyDpb(content.customBounds),
      ...legacyControls(controls.customBounds),
    },
    held: convertedHeld(content.held),
    fit: null,
    fitStart: { values: null, net: null, numerical: false },
  };
};
/* eslint-enable max-params */

const archivedControlsOf = <T>(values: Record<string, T>): Record<string, T> =>
  Object.fromEntries(
    Object.entries(values).filter(([name]) => archivedDpbControls.has(name)),
  );

const legacyControls = <T>(
  modes: Record<string, Record<string, T>>,
): Record<string, Record<string, T>> =>
  Object.fromEntries(
    Object.entries(modes).flatMap(([mode, values]) => {
      const kept = archivedControlsOf(values);

      return mode.startsWith("dpb_") && Object.keys(kept).length > 0
        ? [[mode, kept]]
        : [];
    }),
  );

export const withoutLegacyDpb = <T>(
  modes: Record<string, T>,
): Record<string, T> =>
  Object.fromEntries(
    Object.entries(modes).filter(([mode]) => !mode.startsWith("dpb_")),
  );

/** Preserve the actual fit request, including interpolated points, independently of the raw files. */
export const historicalSource = (
  session: SessionFile,
  migration?: {
    hallMassConvention: HallMassConvention;
    sourceValleyCount: number;
    singleValleyMass: number | undefined;
    band1Degeneracy: number;
    band2Degeneracy: number;
  },
): string => {
  const { data, singleFile, otherSource, ...settings } = session.content;
  void singleFile;
  void otherSource;

  return JSON.stringify({
    format: session.format,
    version: session.version,
    saved: session.saved,
    appVersion: session.appVersion,
    apiVersion: session.apiVersion,
    migration,
    content: {
      ...settings,
      units: Object.fromEntries(
        Object.entries(data).map(([quantity, entry]) => [
          quantity,
          {
            loadedAs: entry.measurement.loaded_as,
            mapping: entry.mapping,
            readAs: entry.readAs,
          },
        ]),
      ),
    },
  });
};
