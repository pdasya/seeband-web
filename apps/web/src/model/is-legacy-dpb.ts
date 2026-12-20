import type { Selection } from "./selection-state";

/** Legacy DPB (m_eff, band gap) fits on the verified method, which the start estimate does not use. */
export function isLegacyDpb(selection: Selection): boolean {
  return selection.model === "dpb" && selection.parameterization === undefined;
}
