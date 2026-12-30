import { FolderOpenIcon } from "lucide-react";
import type { ReactNode } from "react";

import { FIT_MODEL_STRINGS, modelLabel } from "@entities/fit-model";
import {
  type FermiEnergyNotes,
  isFitActive,
  readsFiles,
  type SessionState,
  useSessionStore,
} from "@entities/session";
import { Subscripted } from "@shared/lib/subscripts";
import { Button } from "@shared/ui/button";

import { OPEN_SESSION_STRINGS } from "../config/strings";
import { type Problem, useSessionOpen } from "../model/use-session-open";
import { useStaleRestoredFit } from "../model/use-stale-restored-fit";
import { LegacyMigration } from "./legacy-migration";

const text = OPEN_SESSION_STRINGS.session;

type Restored = NonNullable<SessionState["restored"]>;

/** Opens a file chooser, with no input left in the page, as a file slot's input is the page's own. */
const chooseFile = (onChosen: (file: File) => void) => {
  const input = document.createElement("input");
  input.type = "file";
  input.accept = ".json,application/json";
  input.addEventListener("change", () => {
    const file = input.files?.[0];

    if (file !== undefined) {
      onChosen(file);
    }
  });
  input.click();
};

const problemText = (problem: Problem | null): string => {
  if (problem === null) {
    return "";
  }

  return problem === "migration_failed"
    ? FIT_MODEL_STRINGS.explicitDpb.migrationFailed
    : text.problems[problem];
};

const coreText = (restored: Restored): string => {
  if (restored.serverCoreVersion === null) {
    return text.coreUnknown;
  }

  return restored.serverCoreVersion !== restored.fitCoreVersion
    ? text.otherCore(restored.serverCoreVersion)
    : "";
};

const RestoredNote = ({
  restored,
  shown,
}: {
  restored: Restored;
  shown: boolean;
}) => (
  <p className="m-0 text-xs text-muted-foreground">
    {text.restored(
      new Date(restored.saved).toLocaleString("en-GB"),
      restored.appVersion,
    )}
    {shown && (
      <>
        {" "}
        {text.restoredFit(restored.fitCoreVersion ?? "")} {coreText(restored)}
      </>
    )}
    {restored.stale && <> {text.stale}</>}
  </p>
);

/** Shown once at opening, and gone with the next fit. */
const FermiEnergyNote = ({ notes }: { notes: FermiEnergyNotes }) => {
  const listed = (models: readonly string[]) =>
    models.map((id) => modelLabel(id)).join(", ");
  const { held, bounds, empty } = notes;

  return (
    <div role="status" className="text-xs text-muted-foreground">
      <p className="m-0">
        <Subscripted
          text={
            empty.length > 0
              ? text.fermiEnergy.convertedSome
              : text.fermiEnergy.converted
          }
        />
      </p>
      {held.length > 0 && (
        <p className="m-0">
          <Subscripted text={text.fermiEnergy.held(listed(held))} />
        </p>
      )}
      {bounds.length > 0 && (
        <p className="m-0">
          <Subscripted text={text.fermiEnergy.bounds(listed(bounds))} />
        </p>
      )}
      {empty.length > 0 && (
        <p className="m-0">
          <Subscripted text={text.fermiEnergy.empty(listed(empty))} />
        </p>
      )}
    </div>
  );
};

const SessionDetails = ({
  session,
  restored,
  shown,
}: {
  session: ReturnType<typeof useSessionOpen>;
  restored: SessionState["restored"];
  shown: boolean;
}) => {
  const { busy, problem, pending, cancel, convert, archivedDpb } = session;
  const notes = useSessionStore((state) => state.fermiEnergyNotes);

  return (
    <div className="flex flex-col gap-1.5 empty:hidden">
      {pending && (
        <LegacyMigration
          key={pending.checksum}
          session={pending}
          busy={busy}
          failed={problem === "migration_failed"}
          onCancel={cancel}
          onConvert={convert}
        />
      )}
      <p role="status" className="m-0 text-xs text-destructive empty:hidden">
        {problemText(problem)}
      </p>
      {archivedDpb && (
        <p role="status" className="m-0 text-xs text-muted-foreground">
          {text.archivedDpb}
        </p>
      )}
      {restored !== null && <RestoredNote restored={restored} shown={shown} />}
      {notes !== null && <FermiEnergyNote notes={notes} />}
    </div>
  );
};

/** A fit or a file on its way would end in the restored session, so they finish first. */
const isWorking = (state: SessionState): boolean =>
  isFitActive(state.fit) ||
  readsFiles(state) ||
  state.singleFile?.loading === true;

export const SessionOpen = ({
  children,
}: {
  children?: (button: ReactNode, details: ReactNode) => ReactNode;
} = {}) => {
  const session = useSessionOpen();
  const { open, busy } = session;
  useStaleRestoredFit();
  const restored = useSessionStore((state) => state.restored);
  const fit = useSessionStore((state) => state.fit);
  const working = useSessionStore(isWorking);
  const shown =
    restored !== null &&
    fit.status === "done" &&
    fit.result === restored.result &&
    restored.fitCoreVersion !== null;
  const button = (
    <Button
      variant="outline"
      size="sm"
      disabled={busy || working}
      title={working ? text.waitFirst : text.openHint}
      onClick={() => {
        chooseFile((file) => void open(file));
      }}
    >
      <FolderOpenIcon aria-hidden="true" />
      {busy ? text.opening : text.open}
    </Button>
  );
  const details = (
    <SessionDetails session={session} restored={restored} shown={shown} />
  );

  if (children !== undefined) {
    return <>{children(button, details)}</>;
  }

  return (
    <div className="mt-3 flex flex-col gap-1.5">
      <div>{button}</div>
      {details}
    </div>
  );
};
