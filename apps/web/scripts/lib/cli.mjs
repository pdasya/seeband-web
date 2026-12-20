export const wholeNumberOption = (options, name, min) => {
  const value = Number(options[name]);

  if (!Number.isInteger(value) || value < min) {
    throw new Error(
      `--${name} must be a whole number from ${min}, not ${options[name]}`,
    );
  }

  return value;
};

export const withoutTrailingSlash = (url) => url.replace(/\/$/, "");
