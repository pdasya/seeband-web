import type { Selection } from "../model/selection-state";

/** Legacy DPB (m_eff, band gap) fits on the verified method, which the start estimate does not use. */
export const isLegacyDpb = (selection: Selection): boolean =>
  selection.model === "dpb" && selection.parameterization === undefined;
