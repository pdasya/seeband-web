// Every file in the TypeScript workspaces is named in kebab-case, as `model-panel.tsx`.
import { execFileSync } from "node:child_process";

const ROOTS = ["apps/web", "apps/site", "packages/ui"];
// Names that tools and conventions fix.
const FIXED_NAMES = new Set([
  "README.md",
  "CHANGELOG.md",
  "LICENSE",
  "SKILL.md",
]);
const KEBAB_PART = "[a-z0-9]+(?:-[a-z0-9]+)*";
const KEBAB_NAME = new RegExp(`^${KEBAB_PART}(?:\\.${KEBAB_PART})*$`);

const files = execFileSync("git", ["ls-files", ...ROOTS], { encoding: "utf8" })
  .split("\n")
  .filter(Boolean);
const wrong = files.filter((path) => {
  const name = path.slice(path.lastIndexOf("/") + 1);

  return (
    !FIXED_NAMES.has(name) && !name.startsWith(".") && !KEBAB_NAME.test(name)
  );
});

if (wrong.length > 0) {
  console.error(`Name these files in kebab-case:\n${wrong.join("\n")}`);
  process.exit(1);
}
