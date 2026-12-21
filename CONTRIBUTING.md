# Contributing

Work is tracked in [GitHub issues](https://github.com/pdasya/seeband-web/issues). Each issue title starts with a task ID, such as `[F3]`, and the pinned Roadmap issue shows the order.

## Branches

Name a branch `<task prefix>-<task number>-short-summary`, using the task ID from the issue title. Write the summary in lowercase with hyphens, because Git branch names cannot contain spaces.

| Issue title | Branch                  |
| ----------- | ----------------------- |
| `[F1] ...`  | `F-1-monorepo-skeleton` |
| `[FS8] ...` | `FS-8-run-and-stop`     |

## Commits

Write commit messages in English.

## Pull requests

- Start the title with the task ID, for example `[F3] Add NOTICE and contribution rules`.
- Close the issue from the description, for example `Closes #3`.
- Run `pnpm check` before pushing. The `Python` and `TypeScript` CI checks must pass before merging.
- `pnpm check` skips the extended core regressions. CI runs them nightly and on each push to main; for a change to solvers, tolerances or fits, tick the box in the pull request template, or run `uv run pytest -m extended`.
- CI runs pytest on every CPU with `pytest-xdist`. A test that asserts wall-clock latency gets `@pytest.mark.timing`, and CI runs those alone afterwards. `pnpm check` still runs everything in one process; `uv run pytest -n auto -m "not timing"` is the faster local run.
- Merge with squash, and write a merge message that describes the result of the whole branch.
- Delete the branch after merging.

## Project rules

`CLAUDE.md` lists rules that linters cannot check. The `architecture` and `documentation` skills in `.claude/skills/` cover code boundaries, when calculated numbers may change, and which documents to update with a change.

## Code style

Linters enforce most of it; these are the rules behind them.

- **Structure.** `apps/web/src` follows Feature-Sliced Design: layers `app → pages → widgets → features → entities → shared`, imports only downward, another slice only through its `index.ts`. `pnpm lint` runs Steiger. See "Structure" in `apps/web/README.md`.
- **API structure.** `apps/api/src/seeband_api` is laid out by domain, not by Feature-Sliced Design: `app → domains → shared`, imports only downward, a domain never imports another, and a domain's `worker.py` imports no FastAPI. `lint-imports` checks it. See "Structure" in `apps/api/README.md`.
- **Functions.** Arrow functions everywhere but generators. Stateful helpers are factories (`createLatestOnly(...)`) that keep their state in a plain object, not classes; only errors are classes, as `instanceof` needs them.
- **Blocks.** Every `if`, `else` and loop body in braces, with a blank line before each `return` and `if`.
- **Imports.** Sorted in groups (`node:`, packages, the app's own aliases, relative, then CSS), types with `type`, `obj.key` over `obj["key"]`.
- **Comments.** Only what the code cannot say: physics, deviation and known-issue ids, a non-obvious why, privacy and safety invariants. No restated names, history, plan ids or section markers.
- **Strings.** In the slice's `config/strings.ts`, or `shared/config` when shared.
- **Tests.** Unit tests sit next to their code; `apps/web/tests` holds the build and contract tests, `apps/web/e2e` the browser tests. A change of a function's signature may change how a test calls it, never what it asserts.
- **Core refactors.** A change to fit, model or evaluation code that should not move numbers is checked with `packages/seeband_core/scripts/fit_fingerprint.py`: the output before and after must be byte-identical.

## File names

Files in `apps/web`, `apps/site` and `packages/ui` are named in kebab-case, as `model-panel.tsx`; `pnpm lint` checks it. Python modules keep snake_case, as a module name cannot hold a hyphen.

## Complexity

ESLint and a ruff report flag functions above a complexity of 10, 80 lines (TypeScript), 12 branches or 50 statements (Python), more than 4 parameters or nesting deeper than 4. They warn and do not fail the checks: split such a function along its own steps when you change it, and leave numerical kernels whose evaluation order matters as they are. `pnpm lint:py-complexity` prints the Python report.
