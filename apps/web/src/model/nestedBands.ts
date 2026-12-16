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
