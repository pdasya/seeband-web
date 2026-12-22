const Z_95 = 1.96;

export const ascending = (values) => values.toSorted((a, b) => a - b);

/** Nearest-rank percentile of ascending values. */
export const percentile = (sorted, percent) => {
  const rank = Math.ceil((percent / 100) * sorted.length);

  return sorted[Math.min(sorted.length - 1, rank - 1)];
};

/** 95 % confidence interval of a percentile, from order statistics. */
export const percentileInterval = (sorted, percent) => {
  const count = sorted.length;
  const fraction = percent / 100;
  const expectedRank = count * fraction;
  const halfWidth = Z_95 * Math.sqrt(count * fraction * (1 - fraction));
  const lowIndex = Math.max(0, Math.floor(expectedRank - halfWidth) - 1);
  const highIndex = Math.min(
    count - 1,
    Math.ceil(expectedRank + halfWidth) - 1,
  );

  return [Math.round(sorted[lowIndex]), Math.round(sorted[highIndex])];
};
