export function withCommit(
  version: string,
  commit: string | null | undefined,
): string {
  return commit === null || commit === undefined || commit === ""
    ? version
    : `${version} (commit ${commit})`;
}

export const APP_VERSION = withCommit(__APP_VERSION__, __APP_COMMIT__);
