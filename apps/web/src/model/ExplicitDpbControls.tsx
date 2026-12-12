import { useSessionStore } from "@/session/store";
import { STRINGS } from "@/strings";

const text = STRINGS.explicitDpb;

/**
 * What only an archived or migrated DPB session has: its fixed-density note and the original
 * result. Band types and valley counts are in the band rows.
 */
export function ExplicitDpbControls() {
  const selection = useSessionStore((state) => state.selection);
  const archivedDensity = selection.parameterization === "explicit_density_v1";
  if (!archivedDensity && !selection.legacySource) return null;
  return (
    <div className="flex flex-col gap-2">
      {archivedDensity && (
        <span className="text-xs text-muted-foreground">
          {text.archivedDensity}
        </span>
      )}
      {selection.legacySource && (
        <details className="text-xs">
          <summary>{text.legacyResult}</summary>
          <pre className="max-h-64 overflow-auto whitespace-pre-wrap">
            {selection.legacySource}
          </pre>
        </details>
      )}
    </div>
  );
}
