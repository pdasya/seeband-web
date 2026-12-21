import { useEffect, useRef, useState } from "react";

import {
  fitRequest,
  holdsFiles,
  readSessionFile,
  type Restored,
  restoredSession,
  uncheckedSessionFile,
  useModels,
  useSessionStore,
} from "@entities/session";
import { APP_VERSION } from "@shared/lib/version";

/**
 * In the tab's own storage, so it survives a reload and the site's pages; gone when the tab closes,
 * read by no other tab or site, never sent to the server.
 */
const TAB_SESSION_KEY = "seeband:tab-session";
// After the last change, so that a drag writes once when it rests. A page that goes writes at once.
const SAVE_AFTER_MS = 500;

type KeptOrigin = Omit<Restored, "result">;

interface Kept {
  /** The session, as a session file has it, so that it is checked as one when it is read. */
  file: string;
  restored: KeptOrigin | null;
  restoredFitStands: boolean;
}

const isString = (value: unknown): value is string => typeof value === "string";
const orNullString = (value: unknown) => value === null || isString(value);

const read = (): Kept | null => {
  try {
    const text = sessionStorage.getItem(TAB_SESSION_KEY);

    if (text === null) {
      return null;
    }
    const value: unknown = JSON.parse(text);

    if (typeof value !== "object" || value === null) {
      return null;
    }
    const { file, restored, restoredFitStands } = value as Record<
      string,
      unknown
    >;
    const origin = restored as Record<string, unknown> | null;
    const originOk =
      origin === null ||
      (typeof origin === "object" &&
        isString(origin.saved) &&
        isString(origin.appVersion) &&
        orNullString(origin.fitCoreVersion) &&
        orNullString(origin.serverCoreVersion) &&
        typeof origin.stale === "boolean" &&
        (origin.request === null || typeof origin.request === "object"));

    return isString(file) && originOk && typeof restoredFitStands === "boolean"
      ? (value as Kept)
      : null;
  } catch {
    return null;
  }
};

/** Whether `text` is now the tab's copy. A failed write leaves the last good copy as it was. */
const write = (text: string): boolean => {
  try {
    sessionStorage.setItem(TAB_SESSION_KEY, text);

    return true;
  } catch {
    // Storage blocked or full: the last copy stays, and the leave warning says the rest may go.
    return false;
  }
};

const forget = (): void => {
  try {
    sessionStorage.removeItem(TAB_SESSION_KEY);
  } catch {
    // Nothing to remove.
  }
};

/**
 * Saves after each change and at once when the page goes. Returns false while the tab cannot keep
 * the session, which the leave warning reads.
 */
export const useTabSession = (): boolean => {
  const { data: models } = useModels();
  // What to restore, read once: nothing for a link with a demo, which asks for the demo instead,
  // or for a session already holding data, which wins.
  const [saved] = useState(() => {
    const stored = read();
    const demo = new URLSearchParams(window.location.search).has("demo");

    return stored === null || demo || holdsFiles(useSessionStore.getState())
      ? null
      : stored;
  });
  const [ready, setReady] = useState(saved === null);
  const [kept, setKept] = useState(true);
  const started = useRef(false);

  useEffect(() => {
    if (started.current || saved === null) {
      return;
    }
    started.current = true;
    void (async () => {
      try {
        const opened = await readSessionFile(saved.file, {
          verifyChecksum: false,
        });

        if (!("session" in opened)) {
          forget();

          return;
        }

        // A file loaded in the moment the copy was read wins over it.
        if (holdsFiles(useSessionStore.getState())) {
          return;
        }
        const { session } = opened;
        useSessionStore
          .getState()
          .restoreSession(restoredSession(session.content), {
            saved: session.saved,
            appVersion: session.appVersion,
            fitCoreVersion: session.content.fit?.result.core_version ?? null,
            serverCoreVersion: null,
          });
        const state = useSessionStore.getState();
        useSessionStore.setState({
          restored:
            saved.restored === null
              ? null
              : {
                  ...saved.restored,
                  result:
                    saved.restoredFitStands && state.fit.status === "done"
                      ? state.fit.result
                      : null,
                },
        });
      } catch {
        forget();
      } finally {
        setReady(true);
      }
    })();
  }, [saved]);

  // The latest models, for the request of a fit, read when a save runs.
  const latestModels = useRef(models);
  useEffect(() => {
    latestModels.current = models;
  }, [models]);

  // Writes happen at once, so a later one always lands after an earlier one.
  const save = (): boolean => {
    const state = useSessionStore.getState();
    const list = latestModels.current?.models;
    const file = uncheckedSessionFile(
      state,
      {
        appVersion: APP_VERSION,
        apiVersion: null,
        saved: new Date().toISOString(),
      },
      (inputs) => {
        const built = fitRequest(inputs, list);

        return "request" in built ? built.request : null;
      },
    );
    const { restored, fit } = state;
    const copy: Kept = {
      file: JSON.stringify(file),
      restored:
        restored === null
          ? null
          : {
              saved: restored.saved,
              appVersion: restored.appVersion,
              fitCoreVersion: restored.fitCoreVersion,
              serverCoreVersion: restored.serverCoreVersion,
              request: restored.request,
              stale: restored.stale,
            },
      restoredFitStands:
        restored !== null &&
        fit.status === "done" &&
        fit.result === restored.result,
    };

    return write(JSON.stringify(copy));
  };
  const saveRef = useRef(save);
  useEffect(() => {
    saveRef.current = save;
  });

  // Not before the descriptions are in, as a fit's request is built from them.
  const canSave = ready && models !== undefined;
  useEffect(() => {
    if (!canSave) {
      return undefined;
    }
    let timer: ReturnType<typeof setTimeout> | null = null;
    const now = () => {
      if (timer !== null) {
        clearTimeout(timer);
        timer = null;
      }
      setKept(saveRef.current());
    };
    now();
    const unsubscribe = useSessionStore.subscribe(() => {
      if (timer !== null) {
        clearTimeout(timer);
      }
      timer = setTimeout(now, SAVE_AFTER_MS);
    });
    // A page that goes, as to the site's pages or on a reload, writes what is pending at once.
    const leaving = () => {
      if (timer !== null) {
        now();
      }
    };
    window.addEventListener("pagehide", leaving);

    return () => {
      unsubscribe();
      window.removeEventListener("pagehide", leaving);

      if (timer !== null) {
        clearTimeout(timer);
      }
    };
  }, [canSave]);

  return kept;
};
