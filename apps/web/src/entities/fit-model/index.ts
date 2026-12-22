export { FIT_MODEL_STRINGS } from "./config/strings";
export { bandColor, colorVar } from "./lib/band-colors";
export {
  addBand,
  type Band,
  type BandEdit,
  MAX_BANDS,
  removeBand,
} from "./lib/band-edit";
export {
  bandCount,
  type BandShape,
  configurationOf,
  configurationTypes,
  flippedForType,
  mirroredBounds,
  modelForBands,
  shapeOf,
  singleBandType,
} from "./lib/band-rows";
export { isLegacyDpb } from "./lib/is-legacy-dpb";
export { parameterHint } from "./lib/parameter-hints";
export { positiveOrNull } from "./lib/positive-or-null";
export { shownSlope, SLOPE_LIMIT, typedSlope } from "./lib/slope-draft";
export {
  type BandType,
  type CompositionBand,
  compositionBands,
  isComposition,
  KANE_PARABOLIC_MODEL,
  MAX_VALLEYS,
  THREE_BAND_MODEL,
} from "./model/composition";
export {
  carrierValidationMessage,
  fillsByLevel,
  heldForFit,
  MAX_OFFSET_SLOPE_EV_PER_K,
  NEW_DPB,
  offsetSlope,
  takesOffsetSlope,
} from "./model/explicit-dpb";
export {
  bulkLaw,
  bulkLaws,
  grainBoundariesOffered,
  hasGrainBoundaries,
  withGrainBoundaries,
} from "./model/grain-boundary";
export {
  offsetSymbol,
  searchedBand,
  searchedBands,
} from "./model/nested-bands";
export {
  bandType,
  coreToDisplay,
  displayToCore,
  editableParameters,
  entryRange,
  explorationBounds,
  isShownValue,
  parameterSymbol,
  parameterValues,
  shownValue,
  sliderStep,
  steppedDisplayValue,
  tidy,
  typedDisplayValue,
  visibleParameters,
  withCustomRange,
} from "./model/parameters";
export {
  defaultHeld,
  firstModel,
  fitModeOf,
  heldOf,
  modelLabel,
  modelName,
  offersExplicitDpb,
  settingsFor,
} from "./model/selection";
export type { Selection } from "./model/selection-state";
export { BoundsRow } from "./ui/bounds-row";
export { DegeneracyFields } from "./ui/degeneracy-fields";
