/** Bands 2 and 3 unless the majority band is not band 1; older responses lack the field. */
export function searchedBands(grid: {
  bands_searched?: readonly number[];
}): readonly [number, number] {
  const [first, second] = grid.bands_searched ?? [];

  return first !== undefined && second !== undefined ? [first, second] : [2, 3];
}

export function offsetSymbol(grid: {
  searched?: Readonly<Record<string, unknown>>;
}): string {
  return "b2.edge_offset_k" in (grid.searched ?? {}) ? "E₂ − E₁" : "Δ";
}

/** Band 2, unless KPB's majority band is band 2, which makes band 1 the searched one. */
export function searchedBand(grid: {
  bands_searched?: readonly number[];
}): number {
  return grid.bands_searched?.[0] ?? 2;
}
