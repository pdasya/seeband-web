import fsd from "@feature-sliced/steiger-plugin";
import { defineConfig } from "steiger";

export default defineConfig([
  ...fsd.configs.recommended,
  {
    ignores: ["**/*.test.ts", "**/*.test.tsx", "**/*.fixture.ts"],
  },
  {
    rules: {
      "fsd/import-locality": "error",
      "fsd/no-wildcard-exports": "error",
    },
  },
  {
    // The fit screen is their only user; folded into pages/fit they would make one slice of about
    // 3000 lines. A warning, not off: off hides these files from the rule, which then misses what
    // they import and flags those slices instead.
    files: [
      "./src/widgets/data-bar/**",
      "./src/widgets/model-panel/**",
      "./src/widgets/parameters-panel/**",
      "./src/widgets/fit-panel/**",
      "./src/widgets/result-panel/**",
      "./src/features/load-measurements/**",
      "./src/features/open-session/**",
    ],
    rules: { "fsd/insignificant-slice": "warn" },
  },
]);
