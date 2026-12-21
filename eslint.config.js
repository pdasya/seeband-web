import js from "@eslint/js";
import stylistic from "@stylistic/eslint-plugin";
import preferArrow from "eslint-plugin-prefer-arrow-functions";
import reactHooks from "eslint-plugin-react-hooks";
import simpleImportSort from "eslint-plugin-simple-import-sort";
import tseslint from "typescript-eslint";

// The web app's folder aliases, which would otherwise sort among npm scopes.
const OWN_ALIASES = "@(app|pages|widgets|features|entities|shared|e2e)(/|$)";

export default tseslint.config(
  {
    ignores: [
      "**/dist/**",
      "**/.astro/**",
      "**/node_modules/**",
      ".venv/**",
      ".claude/worktrees/**",
      ".claude/skills/shadcn/**",
    ],
  },
  { ignores: ["packages/api-client/src/schema.d.ts"] },
  {
    files: ["**/*.mjs"],
    languageOptions: {
      globals: {
        AbortController: "readonly",
        AbortSignal: "readonly",
        Buffer: "readonly",
        URL: "readonly",
        console: "readonly",
        fetch: "readonly",
        performance: "readonly",
        process: "writable",
      },
    },
  },
  js.configs.recommended,
  ...tseslint.configs.strict,
  ...tseslint.configs.stylistic,
  {
    files: ["apps/web/**/*.{ts,tsx}"],
    plugins: { "react-hooks": reactHooks },
    rules: {
      ...reactHooks.configs.recommended.rules,
      // A warning does not fail the checks, and a missing dependency is a real bug.
      "react-hooks/exhaustive-deps": "error",
    },
  },
  {
    plugins: {
      "@stylistic": stylistic,
      "prefer-arrow-functions": preferArrow,
      "simple-import-sort": simpleImportSort,
    },
    rules: {
      "@typescript-eslint/no-explicit-any": "error",
      "@typescript-eslint/consistent-type-imports": [
        "error",
        { fixStyle: "inline-type-imports" },
      ],
      "dot-notation": "error",
      curly: ["error", "all"],
      // Stateful helpers are factories; only errors are classes, as `instanceof` needs them.
      "no-restricted-syntax": [
        "error",
        {
          selector: "ClassDeclaration:not([superClass.name=/Error$/])",
          message:
            "Write a factory function that keeps its state in a plain object.",
        },
        {
          selector: "ClassExpression:not([superClass.name=/Error$/])",
          message:
            "Write a factory function that keeps its state in a plain object.",
        },
      ],
      "simple-import-sort/imports": [
        "error",
        {
          groups: [
            ["^node:"],
            [`^(?!${OWN_ALIASES})@?\\w`],
            [`^${OWN_ALIASES}`],
            ["^\\."],
            // CSS last, in its written order, as the cascade depends on it.
            ["^\\u0000"],
          ],
        },
      ],
      "simple-import-sort/exports": "error",
      "prefer-arrow-functions/prefer-arrow-functions": [
        "error",
        {
          returnStyle: "unchanged",
          allowNamedFunctions: false,
          classPropertiesAllowed: false,
        },
      ],
      "@stylistic/padding-line-between-statements": [
        "error",
        { blankLine: "always", prev: "*", next: ["return", "if"] },
      ],
    },
  },
  // Steiger checks src, not the browser tests, which must also use a slice's index.ts.
  {
    files: ["apps/web/e2e/**"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              group: [
                "@pages/*/*",
                "@widgets/*/*",
                "@features/*/*",
                "@entities/*/*",
                "@shared/api/*",
                "@shared/config/*",
                "@shared/ui/transport-chart/*",
              ],
              message: "Import a slice through its index.ts.",
            },
          ],
        },
      ],
    },
  },
  // Complexity warns and does not fail; the shadcn files and tests are left out.
  {
    files: ["apps/web/src/**/*.{ts,tsx}", "packages/ui/src/**/*.{ts,tsx}"],
    ignores: ["**/*.test.{ts,tsx}", "apps/web/src/shared/ui/*.tsx"],
    rules: {
      complexity: ["warn", 10],
      "max-depth": ["warn", 4],
      "max-lines-per-function": [
        "warn",
        { max: 80, skipBlankLines: true, skipComments: true },
      ],
      "max-params": ["warn", 4],
    },
  },
  // Stubs and ignored promises in tests and scripts are empty on purpose, and a stub of a browser
  // class such as ResizeObserver must be a class, as the code under test calls it with `new`.
  {
    files: ["**/*.test.{ts,tsx}", "**/e2e/**", "**/scripts/**"],
    rules: {
      "@typescript-eslint/no-empty-function": "off",
      "no-restricted-syntax": "off",
    },
  },
);
