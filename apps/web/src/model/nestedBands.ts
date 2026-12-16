/**
 * The two bands a nested TPB fit placed on its grids. They are 2 and 3 unless the band of the
 * majority carrier type is not band 1; a response without the field is from before it was sent.
 */
export function searchedBands(grid: {
  bands_searched?: readonly number[];
}): readonly [number, number] {
  const [first, second] = grid.bands_searched ?? [];
  return first !== undefined && second !== undefined ? [first, second] : [2, 3];
}

/**
 * The symbol of the offset a two-band nested fit placed: DPB's Δ, or KPB's E₂ − E₁ (its
 * `b2.edge_offset_k` row).
 */
export function offsetSymbol(grid: {
  searched?: Readonly<Record<string, unknown>>;
}): string {
  return "b2.edge_offset_k" in (grid.searched ?? {}) ? "E₂ − E₁" : "Δ";
}

/**
 * The band a two-band nested fit (DPB, KPB) placed on its grid: band 2 unless KPB's band of the
 * majority carrier type is band 2, which makes band 1 the searched one.
 */
export function searchedBand(grid: {
  bands_searched?: readonly number[];
}): number {
  return grid.bands_searched?.[0] ?? 2;
}
