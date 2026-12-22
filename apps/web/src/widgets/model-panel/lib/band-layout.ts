import {
  type Band,
  bandCount,
  type BandEdit,
  type BandShape,
  type BandType,
  type CompositionBand,
  compositionBands,
  configurationOf,
  configurationTypes,
  FIT_MODEL_STRINGS,
  fitModeOf,
  KANE_PARABOLIC_MODEL,
  MAX_BANDS,
  modelForBands,
  offersExplicitDpb,
  parameterValues,
  type Selection,
  shapeOf,
  singleBandType,
  THREE_BAND_MODEL,
} from "@entities/fit-model";
import type { Schema } from "@shared/api";

const { model: text, composition: compositionText } = FIT_MODEL_STRINGS;

type Models = readonly Schema<"ModelResponse">[];

/** What the band cards show for the selected model, and what an edit may do. */
export interface BandLayout {
  available: ReadonlySet<string>;
  explicitTypes: boolean;
  modelId: string;
  count: number;
  /** Kane + parabolic keeps its bands as a composition, with free types and one Kane band. */
  kane: boolean;
  values: Readonly<Record<string, number>>;
  fixedTypes: boolean;
  composition: readonly CompositionBand[];
  types: readonly (BandType | null)[];
  valleys: readonly number[];
  shapes: readonly BandShape[];
  kaneOffered: boolean;
  /** Where `band-edit` knows the value names; archived and legacy DPB keep their own way. */
  editable: Band[] | null;
}

/**
 * Two bands get their types from the cards only where the API offers explicit DPB, and not in an
 * archived or legacy session, which keeps its own.
 */
const explicitTypesOf = (models: Models, selection: Selection): boolean => {
  const dpb = models.find(({ id }) => id === "dpb");

  return (
    dpb !== undefined &&
    offersExplicitDpb(dpb) &&
    (selection.parameterization ?? "explicit_fermi_v1") === "explicit_fermi_v1"
  );
};

const pairTypes = (
  fixedTypes: boolean,
  selection: Selection,
): readonly (BandType | null)[] =>
  fixedTypes && selection.parameterization === undefined
    ? [null, null]
    : configurationTypes(selection.bandConfiguration ?? "vb_cb");

const bandTypes = ({
  count,
  kane,
  fixedTypes,
  selection,
  values,
  composition,
}: Pick<
  BandLayout,
  "count" | "kane" | "fixedTypes" | "values" | "composition"
> & {
  selection: Selection;
}): readonly (BandType | null)[] => {
  if (count === 1) {
    return [singleBandType(values.band_mass)];
  }

  if (count === 2 && !kane) {
    return pairTypes(fixedTypes, selection);
  }

  return composition.map(({ type }) => type);
};

const bandShapes = ({
  count,
  kane,
  modelId,
  composition,
  types,
}: Pick<
  BandLayout,
  "count" | "kane" | "modelId" | "composition" | "types"
>): readonly BandShape[] => {
  if (count === 1) {
    return [shapeOf(modelId)];
  }

  return kane
    ? composition.map(({ shape }) => shape ?? "parabolic")
    : types.map(() => "parabolic");
};

const kaneOfferedOf = ({
  count,
  kane,
  available,
  explicitTypes,
}: Pick<
  BandLayout,
  "count" | "kane" | "available" | "explicitTypes"
>): boolean =>
  count === 1
    ? available.has(modelForBands(1, "kane"))
    : count === 2 &&
      available.has(KANE_PARABOLIC_MODEL) &&
      (kane || explicitTypes);

const editableBands = ({
  fixedTypes,
  types,
  shapes,
  count,
  valleys,
}: Pick<BandLayout, "fixedTypes" | "types" | "shapes" | "count" | "valleys">):
  Band[] | null =>
  fixedTypes || types.some((type) => type === null)
    ? null
    : types.map((type, at) => ({
        type: type ?? "vb",
        shape: shapes[at] ?? "parabolic",
        valleys: count === 1 ? 1 : (valleys[at] ?? 1),
      }));

const modelValues = ({
  models,
  modelId,
  selection,
  parameters,
}: {
  models: Models;
  modelId: string;
  selection: Selection;
  parameters: Readonly<Record<string, Readonly<Record<string, number>>>>;
}): Record<string, number> => {
  const model = models.find(({ id }) => id === modelId);
  const mode = fitModeOf(model, selection.fitMode);

  return mode === undefined
    ? {}
    : parameterValues(mode, parameters[mode.id], selection);
};

export const bandLayout = ({
  models,
  selection,
  parameters,
}: {
  models: Models;
  selection: Selection;
  parameters: Readonly<Record<string, Readonly<Record<string, number>>>>;
}): BandLayout => {
  const available = new Set(models.map(({ id }) => id));
  const explicitTypes = explicitTypesOf(models, selection);
  const modelId = selection.model ?? "spb";
  const count = bandCount(modelId);
  const kane = modelId === KANE_PARABOLIC_MODEL;
  const values = modelValues({ models, modelId, selection, parameters });
  // Explicit band types exist only for Fermi-energy DPB; archived and legacy DPB keep theirs.
  const fixedTypes =
    !kane && count === 2 && selection.parameterization !== "explicit_fermi_v1";
  const composition = compositionBands(selection);
  const types = bandTypes({
    count,
    kane,
    fixedTypes,
    selection,
    values,
    composition,
  });
  const valleys =
    count === 2 && !kane
      ? [selection.band1Degeneracy, selection.band2Degeneracy]
      : composition.map((band) => band.valleys);
  const shapes = bandShapes({ count, kane, modelId, composition, types });

  return {
    available,
    explicitTypes,
    modelId,
    count,
    kane,
    values,
    fixedTypes,
    composition,
    types,
    valleys,
    shapes,
    kaneOffered: kaneOfferedOf({ count, kane, available, explicitTypes }),
    editable: editableBands({ fixedTypes, types, shapes, count, valleys }),
  };
};

/** An edit the API can take, or null for the way of archived and legacy bands. */
export const usableEdit = (
  layout: BandLayout,
  edit: BandEdit | null,
): BandEdit | null =>
  edit !== null &&
  layout.available.has(edit.model) &&
  (edit.model !== "dpb" || layout.explicitTypes)
    ? edit
    : null;

export const addReason = (
  { count, available }: BandLayout,
  card: typeof text.bandCard,
): string | null => {
  if (count >= MAX_BANDS) {
    return card.bandLimit(MAX_BANDS);
  }

  return available.has(modelForBands(count + 1, "parabolic"))
    ? null
    : card.bandLimit(count);
};

const typeDisabled = (
  { fixedTypes, count, kane, types }: BandLayout,
  { index, option }: { index: number; option: BandType },
): boolean =>
  fixedTypes ||
  (count === 2 &&
    !kane &&
    configurationOf(
      index === 0 ? option : (types[0] ?? "vb"),
      index === 1 ? option : (types[1] ?? "cb"),
    ) === null);

export const typeOptions = (layout: BandLayout, index: number) =>
  (["vb", "cb"] as const).map((option) => ({
    id: option,
    label: compositionText.types[option],
    disabled: typeDisabled(layout, { index, option }),
  }));

const kaneHint = ({ kaneOffered, count }: BandLayout) =>
  !kaneOffered && count > 1
    ? { hint: count >= MAX_BANDS ? text.kaneThreeBands : text.kaneUnavailable }
    : {};

export const shapeOptions = (layout: BandLayout) =>
  (["parabolic", "kane"] as const).map((option) => ({
    id: option,
    label: text.shapeShort[option],
    ariaLabel: text.shapes[option],
    ...(option === "kane" ? kaneHint(layout) : {}),
    disabled:
      option === "kane"
        ? !layout.kaneOffered
        : layout.count === 1 && !layout.available.has(modelForBands(1, option)),
  }));

const dpbSelection = ([
  first,
  second,
]: BandEdit["bands"]): Partial<Selection> => ({
  parameterization: "explicit_fermi_v1",
  bandConfiguration:
    configurationOf(first?.type ?? "vb", second?.type ?? "cb") ?? "vb_cb",
  band1Degeneracy: first?.valleys ?? 1,
  band2Degeneracy: second?.valleys ?? 1,
});

export const selectionOf = (edit: BandEdit): Partial<Selection> => {
  if (edit.model === "dpb") {
    return dpbSelection(edit.bands);
  }

  if (edit.model === THREE_BAND_MODEL || edit.model === KANE_PARABOLIC_MODEL) {
    return {
      bands: edit.bands.map(({ type, valleys, shape }) => ({
        type,
        valleys,
        shape,
      })),
    };
  }

  return {};
};
