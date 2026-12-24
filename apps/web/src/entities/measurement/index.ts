export { MEASUREMENT_STRINGS } from "./config/strings";
export {
  chosenQuantity,
  initialRoles,
  mappingOf,
  type Role,
} from "./lib/column-choice";
export { slotCheck } from "./lib/first-row-check";
export type { LimitedRange } from "./lib/interpolated-ranges";
export { limitedRanges } from "./lib/interpolated-ranges";
export { flagsOf } from "./lib/interpolation-flags";
export {
  errorsAChoiceCanMend,
  errorsAreAboutTheMapping,
  explainingWarnings,
  failureMessage,
  fileWarnings,
  issueMessage,
  noDataMessages,
} from "./lib/messages";
export { quantityFromName } from "./lib/quantity-from-name";
export { sampleName } from "./lib/sample-name";
export {
  sessionMismatches,
  type TemperatureRange,
} from "./lib/temperature-ranges";
export {
  columnOf,
  isUnitDoubt,
  requestMapping,
  type Unit,
  unitDoubtMessage,
  unitDoubts,
  unitIsDefault,
  unitOf,
  UNITS_OF,
  withUnit,
} from "./lib/units";
export {
  type DataMode,
  firstRowOf,
  hasOpenUnitDoubt,
  type InterpolatedQuantities,
  type InterpolationFailureReason,
  loadedAs,
  type SessionData,
  writtenRow,
} from "./model/types";
