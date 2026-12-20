import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);

/** A file a workspace package exports, such as `@seeband/api-client/openapi.json`. */
export const packageFile = (specifier: string): string =>
  require.resolve(specifier);

export const REPO_ROOT = fileURLToPath(
  new URL("../../../../", import.meta.url),
);

// seeband_core is a Python package, so its fixtures are found from the repository root.
export const EXAMPLES_DIR = join(
  REPO_ROOT,
  "packages/seeband_core/tests/fixtures/examples/",
);
